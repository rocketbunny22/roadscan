// Linux ABI shim for termios, USB tty enumeration and classic SocketCAN.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <stddef.h>
#include <sys/file.h>
#include <sys/un.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/can.h>
#include <linux/can/raw.h>
#include <net/if.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

uint64_t rs_millis(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

int rs_observed_at(uint8_t *out, size_t cap) {
    struct timespec now;
    struct tm utc;
    if (cap < 25 || clock_gettime(CLOCK_REALTIME, &now) || !gmtime_r(&now.tv_sec, &utc))
        return 0;
    if (strftime((char *)out, cap, "%Y-%m-%dT%H:%M:%S", &utc) != 19)
        return 0;
    return snprintf((char *)out + 19, cap - 19, ".%03ldZ", now.tv_nsec / 1000000) == 5 ? 24 : 0;
}

static int open_error(int err) {
    if (err == EPERM || err == EACCES)
        return -2;
    if (err == EBUSY || err == EAGAIN || err == EADDRINUSE)
        return -3;
    return err == ENOTTY ? -4 : -1;
}

void rs_io_close(int fd) { close(fd); }

static int device_name(char *dest, size_t cap, const uint8_t *name, size_t len) {
    if (!len || len >= cap || memchr(name, 0, len))
        return -1;
    memcpy(dest, name, len);
    dest[len] = 0;
    return 0;
}

int rs_tty_open(const uint8_t *name, size_t len, uint64_t baud) {
    char path[PATH_MAX];
    struct termios settings;
    speed_t speed;
    switch (baud) {
    case 115200:
        speed = B115200;
        break;
    case 38400:
        speed = B38400;
        break;
    case 9600:
        speed = B9600;
        break;
    default:
        return -1;
    }
    if (device_name(path, sizeof path, name, len))
        return -1;
    int fd = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOCTTY);
    if (fd < 0)
        return open_error(errno);
    // Native workers share the device inode, including by-id aliases. The
    // kernel releases the lock on close or process exit, even on cancellation.
    if (flock(fd, LOCK_EX | LOCK_NB) || tcgetattr(fd, &settings))
        goto error;
    cfmakeraw(&settings);
    settings.c_cflag &= ~(CRTSCTS | CSTOPB);
    settings.c_cflag |= CLOCAL | CREAD;
    if (cfsetspeed(&settings, speed) || tcsetattr(fd, TCSANOW, &settings))
        goto error;
    return fd;
error: {
    int result = open_error(errno);
    close(fd);
    return result;
}
}

static int read_request(const uint8_t *data, size_t n) {
    return (n == 1 && (data[0] == 3 || data[0] == 7 || data[0] == 10)) ||
           (n == 2 && (data[0] == 1 || (data[0] == 9 && data[1] == 2)));
}

static int elm_allowed(const char *cmd) {
    static const char *setup[] = {"ATI", "ATZ", "ATE0", "ATL1", "ATS0", "ATH0", "ATSP0"};
    for (size_t i = 0; i < sizeof setup / sizeof *setup; i++)
        if (!strcmp(cmd, setup[i]))
            return 1;
    size_t n = strlen(cmd);
    if ((n != 2 && n != 4) || strspn(cmd, "0123456789ABCDEF") != n)
        return 0;
    uint8_t bytes[2];
    return sscanf(cmd, "%2hhx%2hhx", &bytes[0], &bytes[1]) == (int)n / 2 &&
           read_request(bytes, n / 2);
}

extern int rs_take_confirmation(void);
extern int rs_pump(void);

// While the dashboard is locked for clearing, keep Qt responsive during I/O.
static int wait_input(struct pollfd *p, int timeout) {
    if (timeout <= 0 || !rs_pump())
        return poll(p, 1, timeout);
    uint64_t deadline = rs_millis() + timeout;
    for (;;) {
        uint64_t now = rs_millis();
        if (now >= deadline)
            return 0;
        int left = (int)(deadline - now);
        int result = poll(p, 1, left > 50 ? 50 : left);
        if (result)
            return result;
        rs_pump();
    }
}

// Return the byte count before the prompt. Zero denotes a timeout, -1 a broken link.
static int prompt(int fd, uint8_t *out, size_t cap, uint64_t deadline) {
    size_t used = 0;
    struct pollfd p = {fd, POLLIN, 0};
    while (used < cap) {
        uint64_t now = rs_millis();
        if (now >= deadline)
            return 0;
        int ready = wait_input(&p, (int)(deadline - now));
        if (ready <= 0)
            return ready;
        ssize_t n = read(fd, out + used, cap - used);
        if (n <= 0)
            return -1;
        uint8_t *end = memchr(out + used, '>', n);
        if (end)
            return end == out ? -1 : (int)(end - out);
        used += n;
    }
    return -2;
}

int rs_elm(int fd, const uint8_t *cmd, size_t n, uint64_t ms, uint8_t *out, size_t cap) {
    char line[8];
    if (!cap || cap > 32768 || !ms || ms > 15000 || device_name(line, sizeof line, cmd, n) || !elm_allowed(line))
        return -1;
    line[n] = '\r';
    if (tcflush(fd, TCIFLUSH) || write(fd, line, n + 1) != (ssize_t)n + 1)
        return -1;
    int result = prompt(fd, out, cap, rs_millis() + ms);
    // Never send a recovery byte when probing an unidentified USB tty.
    if (result || (n == 3 && !memcmp(cmd, "ATI", 3)))
        return result;
    // Interrupt the timed-out operation and require a fresh prompt before reuse.
    if (write(fd, "\003", 1) != 1 || prompt(fd, out, cap, rs_millis() + 2000) <= 0)
        return -3;
    return 0;
}

int rs_usb_ports(uint8_t *out, size_t cap) {
    DIR *dir = opendir("/sys/class/tty");
    if (!dir)
        return -1;
    size_t used = 0;
    struct dirent *ent;
    while ((ent = readdir(dir))) {
        char path[PATH_MAX];
        const char *tty = ent->d_name;
        if (strncmp(tty, "ttyUSB", 6) && strncmp(tty, "ttyACM", 6))
            continue;
        snprintf(path, sizeof path, "/sys/class/tty/%s/device", tty);
        int current = open(path, O_DIRECTORY | O_CLOEXEC);
        for (int depth = 0; depth < 5 && current >= 0; depth++) {
            if (!faccessat(current, "idVendor", R_OK, 0)) {
                char product[256] = {0};
                int p = openat(current, "product", O_RDONLY | O_CLOEXEC);
                if (p >= 0) {
                    ssize_t count = read(p, product, sizeof product - 1);
                    if (count < 0)
                        product[0] = 0;
                    close(p);
                }
                int n = snprintf((char *)out + used, cap - used, "%c/dev/%s\n",
                                 strcasestr(product, "OBDLINK") ? '+' : '-', tty);
                if (n > 0 && (size_t)n < cap - used)
                    used += n;
                break;
            }
            int parent = openat(current, "..", O_DIRECTORY | O_CLOEXEC);
            close(current);
            current = parent;
        }
        if (current >= 0)
            close(current);
    }
    closedir(dir);
    return (int)used;
}

// Abstract AF_UNIX names are scoped to the network namespace. Use the CAN
// interface index, not its changeable name, as the advisory lock identity.
int rs_can_lock(int fd) {
    struct sockaddr_can bound = {0};
    socklen_t size = sizeof bound;
    if (getsockname(fd, (struct sockaddr *)&bound, &size) || bound.can_family != AF_CAN ||
        bound.can_ifindex <= 0)
        return -1;
    struct sockaddr_un lock = {.sun_family = AF_UNIX};
    int len = snprintf(lock.sun_path + 1, sizeof lock.sun_path - 1, "roadscan.can.%d",
                       bound.can_ifindex);
    if (len <= 0 || (size_t)len >= sizeof lock.sun_path - 1)
        return -1;
    int guard = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (guard < 0)
        return open_error(errno);
    if (bind(guard, (struct sockaddr *)&lock, offsetof(struct sockaddr_un, sun_path) + 1 + len)) {
        int error = open_error(errno);
        close(guard);
        return error;
    }
    return guard;
}

int rs_can_open(const uint8_t *name, size_t len) {
    char channel[IF_NAMESIZE];
    if (device_name(channel, sizeof channel, name, len))
        return -1;
    struct sockaddr_can addr = {.can_family = AF_CAN, .can_ifindex = if_nametoindex(channel)};
    if (!addr.can_ifindex)
        return -1;
    int fd = socket(AF_CAN, SOCK_RAW | SOCK_CLOEXEC | SOCK_NONBLOCK, CAN_RAW);
    if (fd < 0)
        return open_error(errno);
    struct can_filter filter = {.can_id = 0x7E8,
                                .can_mask = CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG | 0x7F8};
    if (setsockopt(fd, SOL_CAN_RAW, CAN_RAW_FILTER, &filter, sizeof filter) ||
        bind(fd, (struct sockaddr *)&addr, sizeof addr)) {
        int error = open_error(errno);
        close(fd);
        return error;
    }
    return fd;
}

int rs_can_query(int fd, const uint8_t *data, size_t n) {
    if (!read_request(data, n))
        return -1;
    struct can_frame frame = {.can_id = 0x7DF, .len = 8, .data = {n}};
    memcpy(frame.data + 1, data, n);
    return write(fd, &frame, sizeof frame) == sizeof frame ? 0 : -1;
}

int rs_can_continue(int fd, uint64_t ecu) {
    if (ecu >= 8)
        return -1;
    struct can_frame frame = {.can_id = 0x7E0 + ecu, .len = 8, .data = {0x30}};
    return write(fd, &frame, sizeof frame) == sizeof frame ? 0 : -1;
}

int rs_can_recv(int fd, uint64_t timeout, uint8_t *out, size_t cap) {
    struct pollfd p = {fd, POLLIN, 0};
    if (cap < 9 || timeout > 2000)
        return -1;
    int status = wait_input(&p, (int)timeout);
    if (status <= 0)
        return status;
    struct can_frame frame;
    if (recv(fd, &frame, sizeof frame, MSG_TRUNC) != sizeof frame || frame.len > 8 || frame.can_id < 0x7E8 ||
        frame.can_id > 0x7EF)
        return -1;
    out[0] = frame.can_id - 0x7E8;
    memcpy(out + 1, frame.data, frame.len);
    return 1 + frame.len;
}

// Neither operation accepts caller-provided command bytes or retries.
int rs_clear_serial(int fd, uint8_t *out, size_t cap) {
    if (!rs_take_confirmation() || tcflush(fd, TCIFLUSH) || write(fd, "04\r", 3) != 3)
        return -1;
    return prompt(fd, out, cap, rs_millis() + 5000);
}

int rs_clear_can(int fd) {
    if (!rs_take_confirmation())
        return -1;
    const struct can_frame frame = {.can_id = 0x7DF, .len = 8, .data = {1, 4}};
    return write(fd, &frame, sizeof frame) == sizeof frame ? 0 : -1;
}
