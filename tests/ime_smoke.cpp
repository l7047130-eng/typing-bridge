#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <msctf.h>
#include <wrl/client.h>
#include <cstdio>

using Microsoft::WRL::ComPtr;

constexpr CLSID ServiceId{0x7832ef12, 0xa8e1, 0x4b94, {0x9d, 0x93, 0x65, 0x32, 0x1d, 0x76, 0xe2, 0x2d}};
constexpr wchar_t WindowClass[] = L"TypingBridge.TSF.7832EF12";

int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    HMODULE dll = LoadLibraryW(argv[1]);
    if (!dll) {
        std::printf("LoadLibrary failed: %lu\n", GetLastError());
        return 1;
    }
    using GetFactory = HRESULT (STDAPICALLTYPE*)(REFCLSID, REFIID, void**);
    using CanUnload = HRESULT (STDAPICALLTYPE*)();
    auto factoryFn = reinterpret_cast<GetFactory>(GetProcAddress(dll, "DllGetClassObject"));
    auto canUnload = reinterpret_cast<CanUnload>(GetProcAddress(dll, "DllCanUnloadNow"));
    if (!factoryFn || !canUnload || !GetProcAddress(dll, "DllRegisterServer") ||
        !GetProcAddress(dll, "DllUnregisterServer")) return 3;

    const HRESULT initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(initialized)) return 4;
    ComPtr<ITfThreadMgr> manager;
    ComPtr<IClassFactory> factory;
    ComPtr<ITfTextInputProcessorEx> processor;
    auto hr = CoCreateInstance(CLSID_TF_ThreadMgr, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&manager));
    if (SUCCEEDED(hr)) hr = factoryFn(ServiceId, IID_PPV_ARGS(&factory));
    if (SUCCEEDED(hr)) hr = factory->CreateInstance(nullptr, IID_PPV_ARGS(&processor));
    TfClientId client = TF_CLIENTID_NULL;
    if (SUCCEEDED(hr)) hr = manager->Activate(&client);
    if (SUCCEEDED(hr)) hr = processor->ActivateEx(manager.Get(), client, 0);
    if (FAILED(hr)) {
        std::printf("TSF activation failed: %08lX\n", static_cast<unsigned long>(hr));
        return 5;
    }
    HWND endpoint = FindWindowExW(HWND_MESSAGE, nullptr, WindowClass, nullptr);
    while (endpoint && GetWindowThreadProcessId(endpoint, nullptr) != GetCurrentThreadId()) {
        endpoint = FindWindowExW(HWND_MESSAGE, endpoint, WindowClass, nullptr);
    }
    if (!endpoint || canUnload() != S_FALSE) return 6;
    processor->Deactivate();
    if (IsWindow(endpoint)) return 7;
    manager->Deactivate();
    processor.Reset();
    factory.Reset();
    manager.Reset();
    CoUninitialize();
    if (canUnload() != S_OK) return 8;
    FreeLibrary(dll);
    std::printf("PASS | %zu-bit DLL, COM factory, Windows TSF activation, IPC window, teardown\n", sizeof(void*) * 8);
    return 0;
}
