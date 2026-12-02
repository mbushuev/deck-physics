/* Keep the opening playable and let the player skip it with Start or Escape. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <xinput.h>

/* Initial public fields of a Bink movie handle. */
struct movie {
    DWORD width, height, frames, frame, last_frame, rate, divisor;
};

typedef int (WINAPI *decode_fn)(struct movie *);
typedef void (WINAPI *seek_fn)(struct movie *, DWORD, DWORD);

static INIT_ONCE init = INIT_ONCE_STATIC_INIT;
static decode_fn decode;
static seek_fn seek;
static BOOL button_down;

static BOOL CALLBACK find_decoder(PINIT_ONCE once, PVOID parameter, PVOID *context)
{
    (void)once;
    (void)parameter;
    (void)context;
    HMODULE original = GetModuleHandleA("deck_bl2_video.dll");
    if (!original)
        return FALSE;
    decode = (decode_fn)GetProcAddress(original, "_BinkDoFrame@4");
    seek = (seek_fn)GetProcAddress(original, "_BinkGoto@12");
    return decode != NULL && seek != NULL;
}

static BOOL skip_pressed(void)
{
    DWORD owner = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &owner);
    if (owner != GetCurrentProcessId())
        return FALSE;
    for (DWORD i = 0; i < XUSER_MAX_COUNT; ++i) {
        XINPUT_STATE state;
        if (XInputGetState(i, &state) == ERROR_SUCCESS &&
            (state.Gamepad.wButtons & XINPUT_GAMEPAD_START))
            return TRUE;
    }
    return (GetAsyncKeyState(VK_ESCAPE) & 0x8000) != 0;
}

int WINAPI DecodeFrame(struct movie *movie)
{
    if (!InitOnceExecuteOnce(&init, find_decoder, NULL, NULL))
        return 0;
    /* This signature identifies MegaIntro.bik among the installed movie files. */
    if (movie && movie->frames == 9480 && movie->width == 1280 && movie->height == 720 &&
        movie->rate == 5000000 && movie->divisor == 166833) {
        BOOL down = skip_pressed();
        if (down && !button_down && movie->frame > 1 && movie->frame < movie->frames)
            seek(movie, movie->frames, 1); /* BINKGOTOQUICK */
        button_down = down;
    }
    return decode(movie);
}
