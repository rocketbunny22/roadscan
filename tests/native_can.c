// Test the Linux wire boundary using only local datagram sockets.
#include <assert.h>
#include <linux/can.h>
#include <stdint.h>
#include <sys/socket.h>
#include <unistd.h>

int rs_can_query(int fd, const uint8_t *data, size_t n);
int rs_can_recv(int fd, uint64_t timeout, uint8_t *out, size_t cap);
int rs_can_continue(int fd, uint64_t ecu);
int rs_observed_at(uint8_t *out, size_t cap);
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

    uint8_t query[] = {1, 12};
    assert(rs_can_query(pair[0], query, sizeof query) == 0);
    assert(read(pair[1], &frame, sizeof frame) == sizeof frame);
    assert(frame.can_id == 0x7DF && frame.len == 8);
    assert(frame.data[0] == 2 && frame.data[1] == 1 && frame.data[2] == 12);
    assert(rs_can_continue(pair[0], 8) < 0);
    assert(rs_can_continue(pair[0], 3) == 0);
    assert(read(pair[1], &frame, sizeof frame) == sizeof frame);
    assert(frame.can_id == 0x7E3 && frame.len == 8 && frame.data[0] == 0x30);
    assert(rs_can_recv(pair[0], 0, out, sizeof out) == 0);
    frame = (struct can_frame){.can_id = 0x7EB, .len = 5, .data = {4, 65, 12, 0, 0}};
    assert(write(pair[1], &frame, sizeof frame) == sizeof frame);
    assert(rs_can_recv(pair[0], 0, out, 8) < 0);
    assert(rs_can_recv(pair[0], UINT64_MAX, out, sizeof out) < 0);
    assert(rs_can_recv(pair[0], 0, out, sizeof out) == 6);
    assert(out[0] == 3 && out[1] == 4 && out[2] == 65 && out[3] == 12);
    const uint32_t rejected[] = {0x7E7, 0x7F0, CAN_ERR_FLAG | 0x7EB, CAN_RTR_FLAG | 0x7EB,
                                 CAN_EFF_FLAG | 0x7EB};
    for (size_t i = 0; i < sizeof rejected / sizeof *rejected; i++) {
        frame.can_id = rejected[i];
        assert(write(pair[1], &frame, sizeof frame) == sizeof frame);
        assert(rs_can_recv(pair[0], 0, out, sizeof out) < 0);
    }
    frame.can_id = 0x7EB;
    frame.len = 9;
    assert(write(pair[1], &frame, sizeof frame) == sizeof frame);
    assert(rs_can_recv(pair[0], 0, out, sizeof out) < 0);
    frame.len = 4;
    assert(write(pair[1], &frame, sizeof frame - 1) == sizeof frame - 1);
    assert(rs_can_recv(pair[0], 0, out, sizeof out) < 0);
    assert(rs_observed_at(out, 24) == 0);
    assert(rs_observed_at(out, sizeof out) == 24);
    assert(out[10] == 'T' && out[19] == '.' && out[23] == 'Z' && out[24] == 0);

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
