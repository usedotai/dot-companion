#include <ApplicationServices/ApplicationServices.h>
#include <stdint.h>

/* Public Process Manager query, wrapped because Swift cannot import this
   deprecated C API. No activation or input is performed in this bridge. */
int32_t DotCompanionFrontPID(void) {
    ProcessSerialNumber serial = {0, 0};
    pid_t pid = 0;
    if (GetFrontProcess(&serial) != noErr || GetProcessPID(&serial, &pid) != noErr || pid <= 0) {
        return 0;
    }
    return (int32_t)pid;
}
