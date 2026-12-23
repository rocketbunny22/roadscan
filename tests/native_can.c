// Test the Linux wire boundary using only local datagram sockets.
#include <assert.h>
#include <linux/can.h>
#include <stdint.h>
#include <sys/socket.h>
#include <unistd.h>

int rs_can_query(int fd, const uint8_t *data, size_t n);
int rs_clear_can(int fd);
int rs_elm(int fd, const uint8_t *cmd, size_t n, uint64_t ms, uint8_t *out, size_t cap);

static int confirmed;
int rs_take_confirmation(void) {
    int result = confirmed;
    confirmed = 0;
    return result;
}
int rs_pump(void) { return 0; }

int main(void) {
    int pair[2];
    assert(socketpair(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK, 0, pair) == 0);
    uint8_t payload[] = {4, 0};
    uint8_t out[64];
    struct can_frame frame;
    assert(rs_can_query(pair[0], payload, 1) < 0);
    assert(rs_can_query(pair[0], payload, 2) < 0);
    assert(rs_elm(pair[0], (const uint8_t *)"04", 2, 100, out, sizeof out) < 0);
    assert(rs_clear_can(pair[0]) < 0);
    assert(read(pair[1], &frame, sizeof frame) < 0);

    confirmed = 1;
    assert(rs_clear_can(pair[0]) == 0);
    assert(read(pair[1], &frame, sizeof frame) == sizeof frame);
    assert(frame.can_id == 0x7DF && frame.len == 8);
    assert(frame.data[0] == 1 && frame.data[1] == 4);
    for (int i = 2; i < 8; ++i)
        assert(frame.data[i] == 0);
    assert(rs_clear_can(pair[0]) < 0);
    assert(read(pair[1], &frame, sizeof frame) < 0);
    close(pair[0]);
    close(pair[1]);
}
