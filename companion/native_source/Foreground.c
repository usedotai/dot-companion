#include <ApplicationServices/ApplicationServices.h>
#include <stdint.h>
#include <dlfcn.h>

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

/* Optional WindowServer coordinate support. Fail closed if absent on this OS;
   never replace process-scoped input with a global event as a fallback. */
int32_t DotCompanionSetWindowLocation(CGEventRef event, double x, double y) {
    typedef void (*SetLocation)(CGEventRef, CGPoint);
    SetLocation function = (SetLocation)dlsym(RTLD_DEFAULT, "CGEventSetWindowLocation");
    if (!function) return 0;
    function(event, CGPointMake(x, y));
    return 1;
}
