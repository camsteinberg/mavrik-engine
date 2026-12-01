/* d2dprobe: a 64-bit Windows program that draws with Direct2D, the way a launcher's window does, run by the d2d
 * and prependskip gates. Wine's d2d1 makes its device through d3d10_1 and d3d10core, which in this engine are
 * DXMT's, and DXMT's d3d10core calls D3D11CoreCreateDevice in d3d11.dll. A d3d11.dll put in front of the engine's
 * (WINEDLLPATH_PREPEND, as a launcher does with D3DMetal) that lacks that export ends the process at the first
 * Direct2D device. Each mode runs in its own process, because that end is an abort. Every DLL is loaded by name
 * at run time, so a mode loads only what it names.
 *
 *   stack WHICH   which d3d11.dll this process loads, without making a device: "engine" (it exports
 *                 D3D11CoreCreateDevice, as DXMT's does), "standin" (it exports d2dprobe_standin: the stand-in the
 *                 gates build from this file with -DPROBE_DLL), or "other" (neither, as D3DMetal's). Passes when it
 *                 is WHICH
 *   d3d10-1       D3D10CreateDevice1 with BGRA support at feature level 10.0, the call d2d1's factory makes
 *   dxgi          D3D11CreateDevice with BGRA support, D2D1CreateDevice on its DXGI device, a 64x64 texture's
 *                 surface as the target, cleared to red, then copied to a staging texture and read on the CPU:
 *                 every pixel must be red
 *   hwnd [--hold N]  D2D1CreateFactory, CreateHwndRenderTarget on a visible 320x240 window, cleared to red,
 *                 EndDraw; with --hold, the window stays up N seconds, drawn red again every 100 ms, for a capture
 *
 * Lines: "check\tNAME\tok|FAIL\tDETAIL", then "done\tFAILURES". Exit status: the number of failures. */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <d3d10_1.h>
#include <d3d11.h>
#include <dxgi.h>
#include <d2d1.h>
#include <d2d1_1.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef PROBE_DLL

/* The stand-in d3d11.dll: no Direct3D at all, and one export that says what it is. */
__declspec(dllexport) int d2dprobe_standin(void)
{
    return 1;
}

#else

typedef HRESULT (WINAPI *d3d10_create_device1_fn)(IDXGIAdapter *, D3D10_DRIVER_TYPE, HMODULE, UINT,
                                                   D3D10_FEATURE_LEVEL1, UINT, ID3D10Device1 **);
typedef HRESULT (WINAPI *d3d11_create_device_fn)(IDXGIAdapter *, D3D_DRIVER_TYPE, HMODULE, UINT,
                                                 const D3D_FEATURE_LEVEL *, UINT, UINT, ID3D11Device **,
                                                 D3D_FEATURE_LEVEL *, ID3D11DeviceContext **);
typedef HRESULT (WINAPI *d2d1_create_factory_fn)(D2D1_FACTORY_TYPE, REFIID, const D2D1_FACTORY_OPTIONS *, void **);
typedef HRESULT (WINAPI *d2d1_create_device_fn)(IDXGIDevice *, const D2D1_CREATION_PROPERTIES *, ID2D1Device **);

static const D2D1_COLOR_F red = {1.0f, 0.0f, 0.0f, 1.0f};
static int failures;

static void report(const char *name, int ok, const char *detail)
{
    printf("check\t%s\t%s\t%s\n", name, ok ? "ok" : "FAIL", detail);
    fflush(stdout);
    if (!ok) failures++;
}

static void reportf(const char *name, int ok, const char *fmt, ...)
{
    char detail[256];
    va_list args;
    va_start(args, fmt);
    vsnprintf(detail, sizeof(detail), fmt, args);
    va_end(args);
    report(name, ok, detail);
}

/* proc in dll, or NULL with a failed check named name. */
static FARPROC load(const char *name, const char *dll, const char *proc)
{
    HMODULE module = LoadLibraryA(dll);
    FARPROC fn;
    if (!module)
    {
        reportf(name, 0, "LoadLibrary %s failed, error %lu", dll, GetLastError());
        return NULL;
    }
    if (!(fn = GetProcAddress(module, proc))) reportf(name, 0, "%s has no %s", dll, proc);
    return fn;
}

static void stack(const char *want)
{
    HMODULE d3d11 = LoadLibraryA("d3d11.dll");
    const char *which;
    if (!d3d11)
    {
        reportf("stack", 0, "LoadLibrary d3d11.dll failed, error %lu", GetLastError());
        return;
    }
    if (GetProcAddress(d3d11, "D3D11CoreCreateDevice")) which = "engine";
    else if (GetProcAddress(d3d11, "d2dprobe_standin")) which = "standin";
    else which = "other";
    reportf("stack", !strcmp(which, want), "d3d11.dll is %s (%s), %s wanted", which,
            !strcmp(which, "engine") ? "it exports D3D11CoreCreateDevice"
            : !strcmp(which, "standin") ? "it exports d2dprobe_standin" : "neither export", want);
}

static void d3d10_1(void)
{
    d3d10_create_device1_fn create = (d3d10_create_device1_fn)load("d3d10-1", "d3d10_1.dll", "D3D10CreateDevice1");
    ID3D10Device1 *device = NULL;
    HRESULT hr;
    if (!create) return;
    hr = create(NULL, D3D10_DRIVER_TYPE_HARDWARE, NULL, D3D10_CREATE_DEVICE_BGRA_SUPPORT, D3D10_FEATURE_LEVEL_10_0,
                D3D10_1_SDK_VERSION, &device);
    reportf("d3d10-1", SUCCEEDED(hr) && device, "D3D10CreateDevice1 with BGRA support: hr 0x%08lx", hr);
    if (device) ID3D10Device1_Release(device);
}

/* Every pixel of the 64x64 B8G8R8A8 texture target, read back through a staging copy, is opaque red. */
static void read_red(ID3D11Device *device, ID3D11DeviceContext *context, ID3D11Texture2D *target)
{
    D3D11_TEXTURE2D_DESC desc;
    ID3D11Texture2D *staging = NULL;
    D3D11_MAPPED_SUBRESOURCE map;
    unsigned int x, y, wrong = 0, first = 0;
    HRESULT hr;

    ID3D11Texture2D_GetDesc(target, &desc);
    desc.Usage = D3D11_USAGE_STAGING;
    desc.BindFlags = 0;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    desc.MiscFlags = 0;
    if (FAILED(hr = ID3D11Device_CreateTexture2D(device, &desc, NULL, &staging)))
    {
        reportf("dxgi", 0, "staging texture: hr 0x%08lx", hr);
        return;
    }
    ID3D11DeviceContext_CopyResource(context, (ID3D11Resource *)staging, (ID3D11Resource *)target);
    if (FAILED(hr = ID3D11DeviceContext_Map(context, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map)))
    {
        reportf("dxgi", 0, "map: hr 0x%08lx", hr);
        ID3D11Texture2D_Release(staging);
        return;
    }
    for (y = 0; y < desc.Height; y++)
        for (x = 0; x < desc.Width; x++)
        {
            unsigned int px = *(unsigned int *)((BYTE *)map.pData + y * map.RowPitch + x * 4);
            if (px != 0xffff0000 && !wrong++) first = px;  /* B8G8R8A8: 0xAARRGGBB */
        }
    ID3D11DeviceContext_Unmap(context, (ID3D11Resource *)staging, 0);
    ID3D11Texture2D_Release(staging);
    reportf("dxgi", !wrong, "D2D1CreateDevice on D3D11's DXGI device, a texture cleared red: %u of %u pixels "
            "not red (first 0x%08x)", wrong, desc.Width * desc.Height, first);
}

static void dxgi(void)
{
    d3d11_create_device_fn create = (d3d11_create_device_fn)load("dxgi", "d3d11.dll", "D3D11CreateDevice");
    d2d1_create_device_fn d2d_create;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    IDXGIDevice *dxgi_device = NULL;
    ID2D1Device *d2d = NULL;
    ID2D1DeviceContext *dc = NULL;
    ID3D11Texture2D *texture = NULL;
    IDXGISurface *surface = NULL;
    ID2D1Bitmap1 *bitmap = NULL;
    D3D11_TEXTURE2D_DESC desc = {0};
    D2D1_BITMAP_PROPERTIES1 props = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96.0f, 96.0f,
                                     D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW, NULL};
    const char *step = "D3D11CreateDevice";
    HRESULT hr;

    if (!create) return;
    if (!(d2d_create = (d2d1_create_device_fn)load("dxgi", "d2d1.dll", "D2D1CreateDevice"))) return;
    hr = create(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION,
                &device, NULL, &context);
    if (SUCCEEDED(hr)) step = "QueryInterface IDXGIDevice", hr = ID3D11Device_QueryInterface(device, &IID_IDXGIDevice, (void **)&dxgi_device);
    if (SUCCEEDED(hr)) step = "D2D1CreateDevice", hr = d2d_create(dxgi_device, NULL, &d2d);
    if (SUCCEEDED(hr)) step = "CreateDeviceContext", hr = ID2D1Device_CreateDeviceContext(d2d, D2D1_DEVICE_CONTEXT_OPTIONS_NONE, &dc);
    if (SUCCEEDED(hr))
    {
        desc.Width = desc.Height = 64;
        desc.MipLevels = desc.ArraySize = 1;
        desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
        desc.SampleDesc.Count = 1;
        desc.Usage = D3D11_USAGE_DEFAULT;
        desc.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
        step = "CreateTexture2D", hr = ID3D11Device_CreateTexture2D(device, &desc, NULL, &texture);
    }
    if (SUCCEEDED(hr)) step = "QueryInterface IDXGISurface", hr = ID3D11Texture2D_QueryInterface(texture, &IID_IDXGISurface, (void **)&surface);
    if (SUCCEEDED(hr)) step = "CreateBitmapFromDxgiSurface", hr = ID2D1DeviceContext_CreateBitmapFromDxgiSurface(dc, surface, &props, &bitmap);
    if (SUCCEEDED(hr))
    {
        /* MinGW's C declarations of the Direct2D 1.1 interfaces leave out their base interfaces' methods, so
         * those go through the base interface (ID2D1RenderTarget, IUnknown), whose methods come first. */
        ID2D1DeviceContext_SetTarget(dc, (void *)bitmap);
        ID2D1RenderTarget_BeginDraw((ID2D1RenderTarget *)dc);
        ID2D1RenderTarget_Clear((ID2D1RenderTarget *)dc, &red);
        step = "EndDraw", hr = ID2D1RenderTarget_EndDraw((ID2D1RenderTarget *)dc, NULL, NULL);
    }
    if (FAILED(hr)) reportf("dxgi", 0, "%s: hr 0x%08lx", step, hr);
    else read_red(device, context, texture);

    if (bitmap) IUnknown_Release((IUnknown *)bitmap);
    if (surface) IDXGISurface_Release(surface);
    if (texture) ID3D11Texture2D_Release(texture);
    if (dc) IUnknown_Release((IUnknown *)dc);
    if (d2d) IUnknown_Release((IUnknown *)d2d);
    if (dxgi_device) IDXGIDevice_Release(dxgi_device);
    if (context) ID3D11DeviceContext_Release(context);
    if (device) ID3D11Device_Release(device);
}

static LRESULT CALLBACK wndproc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam)
{
    return DefWindowProcW(hwnd, msg, wparam, lparam);
}

static void pump(void)
{
    MSG msg;
    while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE))
    {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
}

static HRESULT draw_red(ID2D1HwndRenderTarget *target)
{
    ID2D1HwndRenderTarget_BeginDraw(target);
    ID2D1HwndRenderTarget_Clear(target, &red);
    return ID2D1HwndRenderTarget_EndDraw(target, NULL, NULL);
}

static void hwnd(int hold)
{
    d2d1_create_factory_fn create = (d2d1_create_factory_fn)load("hwnd", "d2d1.dll", "D2D1CreateFactory");
    WNDCLASSW wc = {0};
    D2D1_RENDER_TARGET_PROPERTIES props = {0};
    D2D1_HWND_RENDER_TARGET_PROPERTIES hwnd_props = {0};
    ID2D1Factory *factory = NULL;
    ID2D1HwndRenderTarget *target = NULL;
    const char *step = "D2D1CreateFactory";
    RECT rect = {0, 0, 320, 240};
    HWND window;
    HRESULT hr;
    DWORD until;

    if (!create) return;
    wc.lpfnWndProc = wndproc;
    wc.hInstance = GetModuleHandleW(NULL);
    wc.lpszClassName = L"d2dprobe";
    RegisterClassW(&wc);
    AdjustWindowRect(&rect, WS_OVERLAPPEDWINDOW, FALSE);
    window = CreateWindowW(L"d2dprobe", L"d2dprobe", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100,
                           rect.right - rect.left, rect.bottom - rect.top, NULL, NULL, wc.hInstance, NULL);
    if (!window)
    {
        reportf("hwnd", 0, "CreateWindow failed, error %lu", GetLastError());
        return;
    }
    pump();
    hr = create(D2D1_FACTORY_TYPE_SINGLE_THREADED, &IID_ID2D1Factory, NULL, (void **)&factory);
    if (SUCCEEDED(hr))
    {
        hwnd_props.hwnd = window;
        hwnd_props.pixelSize.width = 320;
        hwnd_props.pixelSize.height = 240;
        step = "CreateHwndRenderTarget", hr = ID2D1Factory_CreateHwndRenderTarget(factory, &props, &hwnd_props, &target);
    }
    if (SUCCEEDED(hr)) step = "EndDraw", hr = draw_red(target);
    reportf("hwnd", SUCCEEDED(hr), "%s: hr 0x%08lx", SUCCEEDED(hr) ? "a 320x240 window cleared red, EndDraw" : step, hr);
    for (until = GetTickCount() + hold * 1000u; SUCCEEDED(hr) && hold > 0 && (LONG)(until - GetTickCount()) > 0;)
    {
        pump();
        Sleep(100);
        hr = draw_red(target);
    }
    if (hold > 0) reportf("hold", SUCCEEDED(hr), "%d s, drawn red every 100 ms: hr 0x%08lx", hold, hr);

    if (target) ID2D1HwndRenderTarget_Release(target);
    if (factory) ID2D1Factory_Release(factory);
    DestroyWindow(window);
}

int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "";

    if (!strcmp(mode, "stack") && argc == 3) stack(argv[2]);
    else if (!strcmp(mode, "d3d10-1") && argc == 2) d3d10_1();
    else if (!strcmp(mode, "dxgi") && argc == 2) dxgi();
    else if (!strcmp(mode, "hwnd") && argc == 2) hwnd(0);
    else if (!strcmp(mode, "hwnd") && argc == 4 && !strcmp(argv[2], "--hold")) hwnd(atoi(argv[3]));
    else
    {
        fprintf(stderr, "usage: d2dprobe stack engine|standin|other | d3d10-1 | dxgi | hwnd [--hold N]\n");
        return 100;
    }
    printf("done\t%d\n", failures);
    fflush(stdout);
    return failures;
}

#endif
