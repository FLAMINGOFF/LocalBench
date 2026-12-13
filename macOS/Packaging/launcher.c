// Resolve the app from this executable, even when invoked through a user symlink.
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char path[PATH_MAX], resolved[PATH_MAX], python[PATH_MAX];
    uint32_t size = sizeof path;
    if (_NSGetExecutablePath(path, &size) || !realpath(path, resolved)) {
        fputs("Cannot resolve the LocalBench executable.\n", stderr);
        return 126;
    }
    char *file = strrchr(resolved, '/');
    if (!file) return 126;
    *file = '\0';
    int n = snprintf(python, sizeof python, "%s/../Resources/runtime/bin/python3.12", resolved);
    if (n < 0 || (size_t)n >= sizeof python) return 126;
    // Isolate the interpreter from PYTHONPATH, user packages and the caller's
    // working directory. Never write bytecode to the signed app. exec preserves
    // the PID so pause and stop signals go directly to the benchmark engine.
    char **args = calloc((size_t)argc + 5, sizeof *args);
    if (!args) return 126;
    args[0] = python;
    args[1] = "-I";
    args[2] = "-B";
    args[3] = "-m";
    args[4] = "localbench";
    for (int i = 1; i < argc; i++) args[i + 4] = argv[i];
    execv(python, args);
    perror("Cannot start the bundled LocalBench runtime");
    return 126;
}
