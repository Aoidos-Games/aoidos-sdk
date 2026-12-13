#include <libavcodec/avcodec.h>
#include <libavutil/avutil.h>

#include <stdio.h>
#include <string.h>

int main(void) {
    const char *license = avutil_license();
    const char *configuration = avcodec_configuration();
    if (license == NULL || strstr(license, "LGPL") == NULL || configuration == NULL ||
        strstr(configuration, "--enable-gpl") != NULL || strstr(configuration, "--enable-nonfree") != NULL) {
        fputs("FFmpeg LGPL/configuration check failed\n", stderr);
        return 1;
    }
    printf("FFmpeg license=%s\n", license);
    return 0;
}
