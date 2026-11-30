#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <msctf.h>
#include <inputscope.h>
#include <wrl/client.h>

#include <atomic>
#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <new>
#include <string>

using Microsoft::WRL::ComPtr;

namespace {
constexpr CLSID ServiceId{0x7832ef12, 0xa8e1, 0x4b94, {0x9d, 0x93, 0x65, 0x32, 0x1d, 0x76, 0xe2, 0x2d}};
constexpr GUID ProfileId{0x422847c3, 0x2b5b, 0x4dae, {0xaa, 0x53, 0x62, 0x80, 0xd1, 0x57, 0xf9, 0x3d}};
constexpr GUID InputScopeProperty{0x1713dd5a, 0x68e7, 0x4a5b, {0x9a, 0xf6, 0x59, 0x2a, 0x59, 0x5c, 0x77, 0x8d}};
constexpr LANGID Language = 0x0804;
constexpr wchar_t Name[] = L"跨设备打字";
constexpr wchar_t WindowClass[] = L"TypingBridge.TSF.7832EF12";
constexpr wchar_t ActiveProperty[] = L"TypingBridge.CurrentInput";
constexpr ULONG_PTR Protocol = 0x54424631;
constexpr UINT_PTR ReapTimer = 1;

enum Result : LRESULT { Inactive = 0, Queued = 1, Inserted = 2, Rejected = 3, Uncertain = 4 };
struct Packet {
    uint64_t transaction;
    uint64_t window;
    uint64_t control;
    uint64_t expires;
};
static_assert(sizeof(Packet) == 32);

struct Receipt {
    explicit Receipt(uint64_t expiration) noexcept : expires(expiration) {}
    uint64_t expires;
    Result result = Queued;
};

HINSTANCE module = nullptr;
std::atomic<long> objects{0};
SRWLOCK windowLock = SRWLOCK_INIT;
unsigned windowUsers = 0;

bool ForegroundMatches(const Packet& packet) noexcept {
    const HWND window = GetForegroundWindow();
    if (reinterpret_cast<UINT_PTR>(window) != packet.window || !window) return false;
    DWORD process = 0;
    const DWORD thread = GetWindowThreadProcessId(window, &process);
    if (process != GetCurrentProcessId()) return false;
    GUITHREADINFO info{};
    info.cbSize = sizeof(info);
    if (!GetGUIThreadInfo(thread, &info) || (info.flags & 0x1E)) return false;
    const HWND control = info.hwndFocus ? info.hwndFocus : window;
    if (reinterpret_cast<UINT_PTR>(control) != packet.control) return false;
    wchar_t className[80]{};
    GetClassNameW(control, className, ARRAYSIZE(className));
    CharLowerBuffW(className, static_cast<DWORD>(wcslen(className)));
    return !wcsstr(className, L"edit") || !(GetWindowLongW(control, GWL_STYLE) & ES_PASSWORD);
}

bool PrivateSelection(ITfContext* context, TfEditCookie cookie) noexcept {
    TF_SELECTION selection{};
    ULONG fetched = 0;
    if (FAILED(context->GetSelection(cookie, TF_DEFAULT_SELECTION, 1, &selection, &fetched)) || !fetched) return true;
    ComPtr<ITfRange> range;
    range.Attach(selection.range);
    ComPtr<ITfReadOnlyProperty> property;
    if (FAILED(context->GetAppProperty(InputScopeProperty, &property))) return false;
    VARIANT value{};
    if (FAILED(property->GetValue(cookie, range.Get(), &value))) return false;
    bool result = false;
    if (value.vt == VT_UNKNOWN && value.punkVal) {
        ComPtr<ITfInputScope> inputScope;
        if (SUCCEEDED(value.punkVal->QueryInterface(IID_PPV_ARGS(&inputScope)))) {
            InputScope* scopes = nullptr;
            UINT count = 0;
            if (SUCCEEDED(inputScope->GetInputScopes(&scopes, &count))) {
                for (UINT i = 0; i < count; ++i) {
                    if (scopes[i] == IS_PASSWORD || scopes[i] == IS_NUMERIC_PASSWORD ||
                        scopes[i] == IS_NUMERIC_PIN || scopes[i] == IS_ALPHANUMERIC_PIN) result = true;
                }
                CoTaskMemFree(scopes);
            }
        }
    }
    VariantClear(&value);
    return result;
}

class Service;

class EditSession final : public ITfEditSession {
public:
    EditSession(Service* service, ITfContext* context, Packet packet, std::wstring text,
                std::shared_ptr<Receipt> receipt) noexcept;
    STDMETHODIMP QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid != IID_IUnknown && iid != __uuidof(ITfEditSession)) return E_NOINTERFACE;
        *out = static_cast<ITfEditSession*>(this);
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++refs_; }
    STDMETHODIMP_(ULONG) Release() override {
        auto left = --refs_;
        if (!left) delete this;
        return left;
    }
    STDMETHODIMP DoEditSession(TfEditCookie cookie) override;

private:
    std::atomic<ULONG> refs_{1};
    ComPtr<ITfTextInputProcessorEx> serviceRef_;
    Service* service_;
    ComPtr<ITfContext> context_;
    Packet packet_;
    std::wstring text_;
    std::shared_ptr<Receipt> receipt_;
};

class Service final : public ITfTextInputProcessorEx, public ITfKeyEventSink {
public:
    Service() noexcept { ++objects; }
    STDMETHODIMP QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid == IID_IUnknown || iid == __uuidof(ITfTextInputProcessorEx)) {
            *out = static_cast<ITfTextInputProcessorEx*>(this);
        } else if (iid == __uuidof(ITfTextInputProcessor)) {
            *out = static_cast<ITfTextInputProcessor*>(this);
        } else if (iid == __uuidof(ITfKeyEventSink)) {
            *out = static_cast<ITfKeyEventSink*>(this);
        } else {
            return E_NOINTERFACE;
        }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++refs_; }
    STDMETHODIMP_(ULONG) Release() override {
        auto left = --refs_;
        if (!left) delete this;
        return left;
    }
    STDMETHODIMP Activate(ITfThreadMgr* manager, TfClientId client) override {
        return ActivateEx(manager, client, 0);
    }
    STDMETHODIMP ActivateEx(ITfThreadMgr* manager, TfClientId client, DWORD flags) override {
        if (!manager || client == TF_CLIENTID_NULL) return E_INVALIDARG;
        if (flags & TF_TMAE_SECUREMODE) return E_ACCESSDENIED;
        if (manager_) Deactivate();
        manager_ = manager;
        client_ = client;
        HRESULT result = CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                          IID_PPV_ARGS(&profiles_));
        if (FAILED(result)) {
            Deactivate();
            return result;
        }
        if (SUCCEEDED(manager_.As(&keys_))) {
            if (FAILED(keys_->AdviseKeyEventSink(client_, this, TRUE))) keys_.Reset();
        }
        if (!CreateEndpoint()) {
            Deactivate();
            return E_FAIL;
        }
        return S_OK;
    }
    STDMETHODIMP Deactivate() override {
        if (endpoint_) {
            DestroyWindow(endpoint_);
            endpoint_ = nullptr;
            ReleaseWindowClass();
        }
        if (keys_) {
            keys_->UnadviseKeyEventSink(client_);
            keys_.Reset();
        }
        for (auto& [_, receipt] : receipts_) {
            if (receipt->result == Queued) receipt->result = Rejected;
        }
        receipts_.clear();
        manager_.Reset();
        profiles_.Reset();
        client_ = TF_CLIENTID_NULL;
        return S_OK;
    }

    STDMETHODIMP OnSetFocus(BOOL) override { return S_OK; }
    STDMETHODIMP OnTestKeyDown(ITfContext*, WPARAM, LPARAM, BOOL* eaten) override { return KeepKey(eaten); }
    STDMETHODIMP OnTestKeyUp(ITfContext*, WPARAM, LPARAM, BOOL* eaten) override { return KeepKey(eaten); }
    STDMETHODIMP OnKeyDown(ITfContext*, WPARAM, LPARAM, BOOL* eaten) override { return KeepKey(eaten); }
    STDMETHODIMP OnKeyUp(ITfContext*, WPARAM, LPARAM, BOOL* eaten) override { return KeepKey(eaten); }
    STDMETHODIMP OnPreservedKey(ITfContext*, REFGUID, BOOL* eaten) override { return KeepKey(eaten); }

    bool MatchesContext(const Packet& packet, ITfContext* previous) const noexcept {
        if (GetTickCount64() > packet.expires || !ForegroundMatches(packet)) return false;
        auto current = FocusedContext();
        if (!current) return false;
        ComPtr<IUnknown> a, b;
        return SUCCEEDED(current.As(&a)) &&
            SUCCEEDED(previous->QueryInterface(IID_PPV_ARGS(&b))) && a.Get() == b.Get();
    }

private:
    ~Service() { Deactivate(); --objects; }
    static HRESULT KeepKey(BOOL* eaten) noexcept {
        if (!eaten) return E_POINTER;
        *eaten = FALSE;
        return S_OK;
    }
    ComPtr<ITfContext> FocusedContext() const noexcept {
        TF_INPUTPROCESSORPROFILE active{};
        if (!manager_ || !profiles_ ||
            FAILED(profiles_->GetActiveProfile(GUID_TFCAT_TIP_KEYBOARD, &active)) ||
            active.clsid != ServiceId || active.guidProfile != ProfileId) return {};
        ComPtr<ITfDocumentMgr> document;
        if (FAILED(manager_->GetFocus(&document)) || !document) return {};
        ComPtr<ITfContext> context;
        TF_STATUS status{};
        if (FAILED(document->GetTop(&context)) || !context ||
            FAILED(context->GetStatus(&status)) || (status.dwDynamicFlags & TF_SD_READONLY)) return {};
        return context;
    }

    static LRESULT CALLBACK WindowProc(HWND window, UINT message, WPARAM wParam, LPARAM lParam) noexcept {
        if (message == WM_NCCREATE) {
            auto* create = reinterpret_cast<CREATESTRUCTW*>(lParam);
            SetWindowLongPtrW(window, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(create->lpCreateParams));
        }
        auto* self = reinterpret_cast<Service*>(GetWindowLongPtrW(window, GWLP_USERDATA));
        if (self && message == WM_COPYDATA) {
            try {
                return self->Receive(reinterpret_cast<const COPYDATASTRUCT*>(lParam));
            } catch (...) {
                return Rejected;
            }
        }
        if (self && message == WM_TIMER && wParam == ReapTimer) {
            self->UpdateStatus(window);
            return 0;
        }
        if (message == WM_NCDESTROY) RemovePropW(window, ActiveProperty);
        return DefWindowProcW(window, message, wParam, lParam);
    }

    bool CreateEndpoint() noexcept {
        AcquireSRWLockExclusive(&windowLock);
        if (!windowUsers) {
            WNDCLASSW window{};
            window.lpfnWndProc = WindowProc;
            window.hInstance = module;
            window.lpszClassName = WindowClass;
            if (!RegisterClassW(&window)) {
                ReleaseSRWLockExclusive(&windowLock);
                return false;
            }
        }
        ++windowUsers;
        ReleaseSRWLockExclusive(&windowLock);
        endpoint_ = CreateWindowExW(0, WindowClass, nullptr, 0, 0, 0, 0, 0,
                                    HWND_MESSAGE, nullptr, module, this);
        if (!endpoint_) {
            ReleaseWindowClass();
            return false;
        }
        SetTimer(endpoint_, ReapTimer, 180, nullptr);
        return true;
    }

    static void ReleaseWindowClass() noexcept {
        AcquireSRWLockExclusive(&windowLock);
        if (!--windowUsers) UnregisterClassW(WindowClass, module);
        ReleaseSRWLockExclusive(&windowLock);
    }

    void Reap() {
        const uint64_t now = GetTickCount64();
        for (auto it = receipts_.begin(); it != receipts_.end();) {
            if (it->second->expires + 5000 < now) it = receipts_.erase(it);
            else ++it;
        }
    }

    void UpdateStatus(HWND endpoint) noexcept {
        DWORD focusProcess = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), &focusProcess);
        const bool ready = focusProcess == GetCurrentProcessId() && FocusedContext();
        if (ready && !GetPropW(endpoint, ActiveProperty)) {
            SetPropW(endpoint, ActiveProperty, reinterpret_cast<HANDLE>(1));
        } else if (!ready) {
            RemovePropW(endpoint, ActiveProperty);
        }
        const auto now = GetTickCount64();
        if (now - reapedAt_ >= 1000) {
            Reap();
            reapedAt_ = now;
        }
    }

    LRESULT Receive(const COPYDATASTRUCT* data) {
        if (!data || data->dwData != Protocol || !data->lpData || data->cbData < sizeof(Packet) ||
            data->cbData > sizeof(Packet) + 16000 || (data->cbData - sizeof(Packet)) % sizeof(wchar_t)) return Rejected;
        Packet packet{};
        std::memcpy(&packet, data->lpData, sizeof(packet));
        if (!packet.transaction) return ForegroundMatches(packet) && FocusedContext() ? Inserted : Inactive;
        if (auto found = receipts_.find(packet.transaction); found != receipts_.end()) return found->second->result;
        if (data->cbData == sizeof(Packet)) return Inactive;
        const auto now = GetTickCount64();
        if (packet.expires < now || packet.expires > now + 2500 || !ForegroundMatches(packet)) return Rejected;
        auto context = FocusedContext();
        if (!context) return Inactive;

        Reap();
        if (receipts_.size() >= 80) return Rejected;
        const auto* source = static_cast<const unsigned char*>(data->lpData) + sizeof(packet);
        std::wstring text((data->cbData - sizeof(packet)) / sizeof(wchar_t), L'\0');
        std::memcpy(text.data(), source, text.size() * sizeof(wchar_t));
        if (text.find(L'\0') != std::wstring::npos) return Rejected;

        auto receipt = std::make_shared<Receipt>(packet.expires);
        receipts_.emplace(packet.transaction, receipt);
        ComPtr<ITfEditSession> request;
        request.Attach(new (std::nothrow) EditSession(this, context.Get(), packet, std::move(text), receipt));
        if (!request) {
            receipt->result = Rejected;
            return Rejected;
        }
        HRESULT sessionResult = E_FAIL;
        HRESULT result = context->RequestEditSession(client_, request.Get(), TF_ES_ASYNCDONTCARE | TF_ES_READWRITE, &sessionResult);
        if ((FAILED(result) || FAILED(sessionResult)) && receipt->result == Queued) receipt->result = Rejected;
        return receipt->result;
    }

    std::atomic<ULONG> refs_{1};
    ComPtr<ITfThreadMgr> manager_;
    ComPtr<ITfInputProcessorProfileMgr> profiles_;
    ComPtr<ITfKeystrokeMgr> keys_;
    TfClientId client_ = TF_CLIENTID_NULL;
    HWND endpoint_ = nullptr;
    uint64_t reapedAt_ = 0;
    std::map<uint64_t, std::shared_ptr<Receipt>> receipts_;
};

EditSession::EditSession(Service* service, ITfContext* context, Packet packet, std::wstring text,
                         std::shared_ptr<Receipt> receipt) noexcept
    : serviceRef_(service), service_(service), context_(context), packet_(packet),
      text_(std::move(text)), receipt_(std::move(receipt)) {}

STDMETHODIMP EditSession::DoEditSession(TfEditCookie cookie) {
    if (receipt_->result != Queued || !service_->MatchesContext(packet_, context_.Get()) ||
        PrivateSelection(context_.Get(), cookie) || GetTickCount64() > packet_.expires) {
        receipt_->result = Rejected;
        return S_FALSE;
    }
    ComPtr<ITfInsertAtSelection> writer;
    ComPtr<ITfRange> inserted;
    HRESULT result = context_.As(&writer);
    if (SUCCEEDED(result)) result = writer->InsertTextAtSelection(cookie, 0, text_.data(), static_cast<LONG>(text_.size()), &inserted);
    if (FAILED(result)) {
        receipt_->result = Rejected;
        return result;
    }
    receipt_->result = Inserted;
    if (inserted && SUCCEEDED(inserted->Collapse(cookie, TF_ANCHOR_END))) {
        TF_SELECTION caret{inserted.Get(), {TF_AE_NONE, FALSE}};
        if (FAILED(context_->SetSelection(cookie, 1, &caret))) receipt_->result = Uncertain;
    } else {
        receipt_->result = Uncertain;
    }
    return S_OK;
}

class Factory final : public IClassFactory {
public:
    Factory() noexcept { ++objects; }
    STDMETHODIMP QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid != IID_IUnknown && iid != IID_IClassFactory) return E_NOINTERFACE;
        *out = static_cast<IClassFactory*>(this);
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++refs_; }
    STDMETHODIMP_(ULONG) Release() override {
        auto left = --refs_;
        if (!left) delete this;
        return left;
    }
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto* instance = new (std::nothrow) Service();
        if (!instance) return E_OUTOFMEMORY;
        const HRESULT result = instance->QueryInterface(iid, out);
        instance->Release();
        return result;
    }
    STDMETHODIMP LockServer(BOOL lock) override {
        if (lock) ++objects;
        else --objects;
        return S_OK;
    }
private:
    ~Factory() { --objects; }
    std::atomic<ULONG> refs_{1};
};

std::wstring RegistryPath() {
    wchar_t id[40]{};
    StringFromGUID2(ServiceId, id, ARRAYSIZE(id));
    return std::wstring(L"Software\\Classes\\CLSID\\") + id;
}

HRESULT SetString(HKEY key, const wchar_t* name, const wchar_t* value) noexcept {
    return HRESULT_FROM_WIN32(RegSetValueExW(key, name, 0, REG_SZ, reinterpret_cast<const BYTE*>(value),
                                              static_cast<DWORD>((wcslen(value) + 1) * sizeof(wchar_t))));
}

HRESULT UpdateRegistration(bool install) {
    const HRESULT initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(initialized) && initialized != RPC_E_CHANGED_MODE) return initialized;
    struct ComCleanup {
        bool uninitialize;
        ~ComCleanup() { if (uninitialize) CoUninitialize(); }
    } cleanup{SUCCEEDED(initialized)};
    const auto path = RegistryPath();
    const GUID& category = GUID_TFCAT_TIP_KEYBOARD;
    ComPtr<ITfCategoryMgr> categories;
    ComPtr<ITfInputProcessorProfileMgr> profiles;
    HRESULT result = CoCreateInstance(CLSID_TF_CategoryMgr, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&categories));
    if (SUCCEEDED(result)) {
        result = CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                  IID_PPV_ARGS(&profiles));
    }
    if (FAILED(result)) return result;
    if (!install) {
        ComPtr<ITfInputProcessorProfiles> enabled;
        if (SUCCEEDED(profiles.As(&enabled))) enabled->EnableLanguageProfile(ServiceId, Language, ProfileId, FALSE);
        profiles->UnregisterProfile(ServiceId, Language, ProfileId, 0);
        categories->UnregisterCategory(ServiceId, category, ServiceId);
        const LSTATUS status = RegDeleteTreeW(HKEY_LOCAL_MACHINE, path.c_str());
        return status == ERROR_FILE_NOT_FOUND ? S_OK : HRESULT_FROM_WIN32(status);
    }

    wchar_t file[MAX_PATH]{};
    const DWORD length = GetModuleFileNameW(module, file, ARRAYSIZE(file));
    if (!length || length >= ARRAYSIZE(file)) return E_FAIL;
    HKEY clsid = nullptr;
    HKEY implementation = nullptr;
    result = HRESULT_FROM_WIN32(RegCreateKeyExW(HKEY_LOCAL_MACHINE, path.c_str(), 0, nullptr, 0,
                                                KEY_WRITE, nullptr, &clsid, nullptr));
    if (SUCCEEDED(result)) result = SetString(clsid, nullptr, Name);
    if (SUCCEEDED(result)) {
        result = HRESULT_FROM_WIN32(RegCreateKeyExW(clsid, L"InprocServer32", 0, nullptr, 0,
                                                    KEY_WRITE, nullptr, &implementation, nullptr));
    }
    if (SUCCEEDED(result)) result = SetString(implementation, nullptr, file);
    if (SUCCEEDED(result)) result = SetString(implementation, L"ThreadingModel", L"Apartment");
    if (implementation) RegCloseKey(implementation);
    if (clsid) RegCloseKey(clsid);
    if (FAILED(result)) return result;

    result = categories->RegisterCategory(ServiceId, category, ServiceId);
    if (SUCCEEDED(result)) {
        result = profiles->RegisterProfile(ServiceId, Language, ProfileId, Name, ARRAYSIZE(Name) - 1,
                                           file, length, 0, nullptr, 0, TRUE, 0);
    }
    if (SUCCEEDED(result)) {
        ComPtr<ITfInputProcessorProfiles> enabled;
        if (SUCCEEDED(profiles.As(&enabled))) enabled->EnableLanguageProfile(ServiceId, Language, ProfileId, TRUE);
    } else {
        categories->UnregisterCategory(ServiceId, category, ServiceId);
        RegDeleteTreeW(HKEY_LOCAL_MACHINE, path.c_str());
    }
    return result;
}
}  // namespace

extern "C" BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, void*) {
    if (reason == DLL_PROCESS_ATTACH) {
        module = instance;
        DisableThreadLibraryCalls(instance);
    }
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID iid, void** out) {
    if (!out) return E_POINTER;
    *out = nullptr;
    if (clsid != ServiceId) return CLASS_E_CLASSNOTAVAILABLE;
    auto* factory = new (std::nothrow) Factory();
    if (!factory) return E_OUTOFMEMORY;
    const HRESULT result = factory->QueryInterface(iid, out);
    factory->Release();
    return result;
}

STDAPI DllCanUnloadNow() { return objects == 0 ? S_OK : S_FALSE; }
STDAPI DllRegisterServer() {
    try { return UpdateRegistration(true); } catch (...) { return E_FAIL; }
}
STDAPI DllUnregisterServer() {
    try { return UpdateRegistration(false); } catch (...) { return E_FAIL; }
}
