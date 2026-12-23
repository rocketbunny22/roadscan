// Thin native bindings. Each CLI process uses a single SQLite statement at a time.
#include <QByteArray>
#include <QSaveFile>
#include <sqlite3.h>
#include <cstring>
#include <climits>

static sqlite3 *db;
static sqlite3_stmt *statement;
static QByteArray error;
static QByteArray result;

extern "C" {
void rs_close_db() {
    sqlite3_finalize(statement);
    statement = nullptr;
    sqlite3_close(db);
    db = nullptr;
}

int rs_open_db(const char *path, size_t n) {
    if (sqlite3_open(QByteArray(path, n).constData(), &db) != SQLITE_OK) {
        error = sqlite3_errmsg(db);
        rs_close_db();
        return 0;
    }
    sqlite3_busy_timeout(db, 2000);
    return 1;
}

int rs_query(const char *sql, size_t n, const char *param, size_t len) {
    sqlite3_finalize(statement);
    statement = nullptr;
    if (n > INT_MAX || len > INT_MAX ||
        sqlite3_prepare_v2(db, sql, int(n), &statement, nullptr) != SQLITE_OK ||
        (len && sqlite3_bind_text(statement, 1, param, int(len), SQLITE_TRANSIENT) != SQLITE_OK)) {
        error = sqlite3_errmsg(db);
        return 0;
    }
    return 1;
}

int rs_step() {
    int rc = sqlite3_step(statement);
    if (rc == SQLITE_DONE)
        return 0;
    if (rc == SQLITE_ROW) {
        const auto *text = sqlite3_column_text(statement, 0);
        if (text) {
            result = QByteArray(reinterpret_cast<const char *>(text),
                                sqlite3_column_bytes(statement, 0));
            return 1;
        }
    }
    error = sqlite3_errmsg(db);
    return -1;
}

int rs_write_file(const char *path, size_t n, const char *data, size_t len) {
    QSaveFile file(QString::fromUtf8(path, n));
    if (file.open(QIODevice::WriteOnly) &&
        file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner) &&
        file.write(data, len) == qint64(len) && file.commit())
        return 1;
    error = file.errorString().toUtf8();
    return 0;
}

size_t rs_copy(int failed, char *dest, size_t capacity) {
    auto &src = failed ? error : result;
    if (capacity && capacity >= size_t(src.size()))
        memcpy(dest, src.constData(), src.size());
    return src.size();
}
}
