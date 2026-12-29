// One SQLite statement per CLI process. rs_copy borrows the current row only
// until the next step/finalize, then returns owned bytes to Blood.
#include <sqlite3.h>
#include <cerrno>
#include <climits>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <unistd.h>

namespace {
sqlite3 *db;
sqlite3_stmt *statement;
const char *error = "History unavailable";
constexpr int row_limit = 1024 * 1024;

// The shared schema uses a plain table. Reject SQL originating in a view
// or trigger, including AFTER INSERT hooks that can erase a successful save.
int authorize(void *, int, const char *, const char *, const char *, const char *origin) {
    return origin ? SQLITE_DENY : SQLITE_OK;
}

int failure(const char *reason) {
    error = reason;
    return 0;
}

bool path_parts(const char *path, size_t n, char (&buffer)[PATH_MAX], char *&leaf) {
    if (!n || n >= sizeof buffer || memchr(path, 0, n))
        return false;
    memcpy(buffer, path, n);
    buffer[n] = 0;
    leaf = strrchr(buffer, '/');
    if (leaf)
        *leaf++ = 0;
    else
        leaf = buffer;
    return *leaf && strcmp(leaf, ".") && strcmp(leaf, "..");
}

bool private_database(const char *dir, const char *path) {
    if (mkdir(dir, 0700) < 0 && errno != EEXIST)
        return false;
    struct stat info;
    if (lstat(dir, &info) || !S_ISDIR(info.st_mode) || info.st_uid != geteuid() ||
        (info.st_mode & 0022))
        return false;
    // Preserve permissions on existing databases created by the Python client.
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd >= 0)
        return close(fd) == 0;
    return errno == EEXIST && !lstat(path, &info) && S_ISREG(info.st_mode) &&
           info.st_uid == geteuid() && info.st_nlink == 1;
}

int atomic_write(int dir, const char *leaf, const char *data, size_t len) {
    struct stat info;
    if (!fstatat(dir, leaf, &info, AT_SYMLINK_NOFOLLOW)) {
        if (!S_ISREG(info.st_mode) || info.st_uid != geteuid() || !(info.st_mode & 0200))
            return failure("Unsafe or read-only export destination");
    } else if (errno != ENOENT)
        return failure("Cannot inspect export destination");

    unsigned long long random;
    if (getrandom(&random, sizeof random, 0) != sizeof random)
        return failure("Cannot create private export name");
    char tmp[48];
    snprintf(tmp, sizeof tmp, ".roadscan-%016llx.tmp", random);
    int fd = openat(dir, tmp, O_CREAT | O_EXCL | O_NOFOLLOW | O_WRONLY | O_CLOEXEC, 0600);
    if (fd < 0)
        return failure("Cannot create private export file");
    size_t pos = 0;
    while (pos < len) {
        ssize_t n = write(fd, data + pos, len - pos);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            break;
        pos += size_t(n);
    }
    bool complete = pos == len && fsync(fd) == 0;
    if (close(fd) == 0 && complete && !renameat(dir, tmp, dir, leaf))
        return 1;
    unlinkat(dir, tmp, 0);
    return failure("Could not commit export. Check permissions and free space.");
}
} // namespace

extern "C" {
void rs_close_db() {
    sqlite3_finalize(statement);
    statement = nullptr;
    sqlite3_close(db);
    db = nullptr;
}

int rs_open_db(const char *path, size_t n) {
    char dir[PATH_MAX], file[PATH_MAX], *leaf;
    if (!path_parts(path, n, dir, leaf) || dir[0] != '/' || strcmp(leaf, "scans.db"))
        return failure("Invalid history path");
    memcpy(file, path, n);
    file[n] = 0;
    if (!private_database(dir, file))
        return failure("Cannot open a private history database. Check ownership and permissions.");
    int rc = sqlite3_open_v2(file, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW, nullptr);
    if (rc == SQLITE_OK)
        rc = sqlite3_busy_timeout(db, 1500);
    if (rc == SQLITE_OK)
        rc = sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, nullptr);
    if (rc == SQLITE_OK)
        rc = sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, nullptr);
    if (rc == SQLITE_OK)
        rc = sqlite3_set_authorizer(db, authorize, nullptr);
    if (rc != SQLITE_OK) {
        rs_close_db();
        return failure(sqlite3_errstr(rc));
    }
    sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 2 * row_limit);
    return 1;
}

int rs_query(const char *sql, size_t n, const char *param, size_t len) {
    sqlite3_finalize(statement);
    statement = nullptr;
    if (!db || n > INT_MAX || len > row_limit)
        return failure("History query or record exceeds size limit");
    int rc = sqlite3_prepare_v2(db, sql, int(n), &statement, nullptr);
    if (rc == SQLITE_OK && len)
        rc = sqlite3_bind_text(statement, 1, param, int(len), SQLITE_TRANSIENT);
    if (rc == SQLITE_AUTH)
        return failure("Unsupported history trigger or view. Scan not saved.");
    return rc == SQLITE_OK ? 1 : failure(sqlite3_errstr(rc));
}

int rs_changes() { return sqlite3_changes(db); }

int rs_step() {
    int rc = sqlite3_step(statement);
    if (rc == SQLITE_DONE)
        return 0;
    if (rc == SQLITE_ROW) {
        if (sqlite3_column_type(statement, 0) == SQLITE_TEXT && sqlite3_column_text(statement, 0) &&
            sqlite3_column_bytes(statement, 0) <= row_limit)
            return 1;
        error = "Invalid or oversized history record";
    } else
        error = sqlite3_errstr(rc);
    return -1;
}

int rs_write_file(const char *path, size_t n, const char *data, size_t len) {
    char parts[PATH_MAX], *leaf;
    if (!path_parts(path, n, parts, leaf) || !strcmp(leaf, "scans.db") ||
        !strncmp(leaf, "scans.db-", 9))
        return failure("Invalid or reserved export destination");
    const char *parent = leaf == parts ? "." : (*parts ? parts : "/");
    int dir = open(parent, O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (dir < 0)
        return failure("Cannot open export directory");
    int status = atomic_write(dir, leaf, data, len);
    close(dir);
    return status;
}

size_t rs_copy(int failed, char *dest, size_t capacity) {
    const void *src = failed ? static_cast<const void *>(error) : sqlite3_column_text(statement, 0);
    size_t n = failed ? strlen(error) : size_t(sqlite3_column_bytes(statement, 0));
    if (n && capacity >= n)
        memcpy(dest, src, n);
    return n;
}
}
