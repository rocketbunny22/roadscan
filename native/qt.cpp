// Qt objects never cross the ABI. Blood drives the event loop on the main thread.
#include "gauges.h"
#include <QApplication>
#include <QComboBox>
#include <QDialog>
#include <QFileDialog>
#include <QCheckBox>
#include <QCloseEvent>
#include <QLineEdit>
#include <QHeaderView>
#include <QScreen>
#include <QDateTime>
#include <QShortcut>
#include <QLabel>
#include <QPlainTextEdit>
#include <QProcess>
#include <QPushButton>
#include <QQueue>
#include <QTableWidget>
#include <QTimer>
#include <QTextDocument>
#include <cstring>
#include <QVBoxLayout>

namespace {
QLabel *label(const QString &text, const char *role) {
    auto *l = new QLabel(text);
    l->setObjectName(role);
    l->setTextFormat(Qt::PlainText);
    l->setWordWrap(strcmp(role, "badge") != 0);
    l->setTextInteractionFlags(Qt::TextSelectableByMouse);
    return l;
}

QTableWidget *table(QStringList headers) {
    auto *t = new QTableWidget(0, headers.size());
    t->setHorizontalHeaderLabels(headers);
    t->verticalHeader()->hide();
    t->verticalHeader()->setDefaultSectionSize(38);
    t->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    t->horizontalHeader()->setSectionResizeMode(0, QHeaderView::Stretch);
    t->setEditTriggers(QAbstractItemView::NoEditTriggers);
    t->setSelectionBehavior(QAbstractItemView::SelectRows);
    t->setAlternatingRowColors(true);
    t->setShowGrid(false);
    return t;
}

struct Form : QWidget {
    QComboBox *picker = new QComboBox;
    QPushButton *buttons[6];
    QLabel *labels[6];
    Gauges *gauges = new Gauges;
    QTableWidget *live = table({"Sensor", "Value", "Unit", "Observed"});
    QLineEdit *filter = new QLineEdit;
    QPlainTextEdit *codes = new QPlainTextEdit;
    QProcess worker;
    QQueue<int> events;
    QByteArray data, pending, diagnostic;
    bool stopping = false;
    bool closing = false;
    bool oversized = false;
    quint64 generation = 0;
    QStringList args;
    bool streaming = false;

    bool locked = false;
    bool armed = false;

    void closeEvent(QCloseEvent *event) override {
        if (locked) {
            event->ignore();
        } else if (worker.state() != QProcess::NotRunning) {
            closing = true;
            event->ignore();
            setEnabled(false);
            stop();
        } else {
            QWidget::closeEvent(event);
        }
    }

    Form() {
        setWindowTitle("RoadScan");
        resize(QSize(1120, 830).boundedTo(screen()->availableSize()));
        auto *layout = new QVBoxLayout(this);
        layout->setContentsMargins(26, 22, 26, 22);
        layout->setSpacing(11);
        auto *top = new QHBoxLayout;
        top->addWidget(label("RoadScan", "title"));
        top->addStretch();
        buttons[5] = new QPushButton("Scan report…");
        buttons[5]->setEnabled(false);
        top->addWidget(buttons[5]);
        connect(buttons[5], &QPushButton::clicked, this, [this] { events.enqueue(11); });
        top->addWidget(label("Use only while safely parked", "badge"));
        layout->addLayout(top);
        auto *controls = new QHBoxLayout;
        controls->addWidget(picker, 1);
        picker->setMinimumContentsLength(18);
        picker->setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
        for (int i = 0; i < 4; ++i) {
            buttons[i] = new QPushButton;
            controls->addWidget(buttons[i]);
            connect(buttons[i], &QPushButton::clicked, this, [this, i] { events.enqueue(i + 1); });
        }
        buttons[1]->setObjectName("primary");
        connect(picker, &QComboBox::activated, this, [this] { events.enqueue(5); });
        layout->addLayout(controls);
        auto *cards = new QHBoxLayout;
        const char *names[] = {"VEHICLE IDENTIFICATION", "CHECK ENGINE", "READINESS",
                               "TROUBLE CODES"};
        for (int i = 0; i < 4; ++i) {
            auto *panel = new QFrame;
            panel->setObjectName("panel");
            auto *box = new QVBoxLayout(panel);
            box->addWidget(label(names[i], "caption"));
            labels[i] = label("—", "metric");
            box->addWidget(labels[i]);
            cards->addWidget(panel, i == 0 ? 3 : 2);
        }
        layout->addLayout(cards);
        layout->addWidget(gauges);
        auto *panes = new QHBoxLayout;
        auto *left = new QVBoxLayout;
        auto *tableBar = new QHBoxLayout;
        tableBar->addWidget(label("Sensor readings", "section"));
        tableBar->addStretch();
        filter->setPlaceholderText("Filter signals");
        filter->setAccessibleName("Filter sensor readings");
        filter->setMaxLength(100);
        tableBar->addWidget(filter);
        left->addLayout(tableBar);
        connect(filter, &QLineEdit::textChanged, this, [this] { filterRows(); });
        auto *shortcut = new QShortcut(QKeySequence::Find, this);
        connect(shortcut, &QShortcut::activated, filter, [this] {
            filter->setFocus();
            filter->selectAll();
        });
        connect(&gauges->stale, &QTimer::timeout, this, [this] { refreshAge(); });
        left->addWidget(live);
        panes->addLayout(left, 3);
        auto *right = new QVBoxLayout;
        right->addWidget(label("Diagnostic trouble codes", "section"));
        codes->setReadOnly(true);
        right->addWidget(codes);
        buttons[4] = new QPushButton("Clear codes…");
        buttons[4]->setEnabled(false);
        buttons[4]->setObjectName("clear");
        connect(buttons[4], &QPushButton::clicked, this, [this] { events.enqueue(9); });
        right->addWidget(buttons[4]);
        panes->addLayout(right, 2);
        layout->addLayout(panes, 1);
        labels[4] = label("", "warnings");
        labels[4]->setMaximumHeight(96);
        labels[4]->hide();
        labels[5] = label("", "status");
        layout->addWidget(labels[4]);
        layout->addWidget(labels[5]);
        connect(&worker, &QProcess::readyReadStandardOutput, this, [this] {
            const auto chunk = worker.readAllStandardOutput();
            if (stopping || oversized)
                return;
            // Both sides run locally, but a worker can be reporting malformed adapter input.
            if (pending.size() + chunk.size() > (streaming ? 256 * 1024 : 4 * 1024 * 1024)) {
                oversized = true;
                worker.kill();
                return;
            }
            pending += chunk;
            if (streaming) {
                auto last = pending.lastIndexOf('\n');
                if (last >= 0) {
                    auto first = last ? pending.lastIndexOf('\n', last - 1) + 1 : 0;
                    data = pending.mid(first, last - first);
                    pending.remove(0, last + 1);
                    if (!events.contains(6))
                        events.enqueue(6);
                }
            }
        });
        connect(&worker, &QProcess::readyReadStandardError, this, [this] {
            auto error = worker.readAllStandardError();
            if (!stopping)
                diagnostic += error.left(16384 - diagnostic.size());
        });
        connect(&worker, &QProcess::finished, this, [this](int rc, QProcess::ExitStatus end) {
            completed(end == QProcess::NormalExit && rc == 0 && !streaming && !oversized);
        });
        connect(&worker, &QProcess::errorOccurred, this, [this](QProcess::ProcessError err) {
            if (err == QProcess::FailedToStart) {
                diagnostic = "Cannot start the diagnostic worker. Check the installation.";
                completed(false);
            }
        });
        connect(&worker, &QProcess::started, this, [this] {
            if (stopping)
                worker.terminate();
        });
    }

    // The worker emits one batch after polling all selected PIDs. Earlier
    // replies may already be stale by the time the final one arrives.
    void refreshAge(QDateTime now = QDateTime::currentDateTimeUtc()) {
        if (!gauges->running)
            return;
        gauges->stale.stop();
        constexpr int maxAge = 5000;
        int fresh = 0, expired = 0, next = maxAge;
        for (int i = 0; i < live->rowCount(); ++i) {
            auto *stamp = live->item(i, 3);
            auto observed = stamp->data(Qt::UserRole).toDateTime();
            if (!observed.isValid())
                continue;
            auto age = observed.msecsTo(now);
            if (age < 0 || age >= maxAge) {
                stamp->setText("Stale");
                ++expired;
            } else {
                next = qMin(next, maxAge - int(age));
                ++fresh;
            }
        }
        for (auto &s : gauges->sensors) {
            auto age = s.observed.msecsTo(now);
            s.expired = !s.values.isEmpty() && (!s.observed.isValid() || age < 0 || age >= maxAge);
        }
        for (int i = 0; i < gauges->choices.size(); ++i) {
            auto pid = gauges->choices[i]->currentData().toInt();
            gauges->dials[i]->display(gauges->sensors.value(pid));
        }
        if (fresh)
            gauges->stale.start(next);
        QString status = fresh ? (expired ? "Live · Some stale" : "Live")
                               : (expired ? "Stale" : "No fresh readings");
        gauges->state->setText(status + "   ·   " + gauges->updated + "   /   " + gauges->rate +
                               (gauges->sensors.isEmpty() ? "   /   Table only" : "   /   Last 60 polls"));
    }

    void filterRows() {
        const auto query = filter->text().trimmed();
        for (int i = 0; i < live->rowCount(); ++i)
            live->setRowHidden(i, !live->item(i, 0)->text().contains(query, Qt::CaseInsensitive));
    }

    void completed(bool success) {
        if (streaming)
            gauges->monitor(false);
        if (closing) {
            close();
            return;
        }
        events.removeAll(6);
        if (stopping) {
            stopping = false;
            events.enqueue(10);
        } else if (success) {
            data = std::move(pending);
            events.enqueue(7);
        } else {
            if (oversized)
                diagnostic = "Diagnostic worker output exceeded its size limit.";
            events.enqueue(8);
        }
    }

    void start(bool monitor) {
        // Never reuse a process or its buffers before the previous generation is reaped.
        if (worker.state() != QProcess::NotRunning || stopping) {
            args.clear();
            return;
        }
        ++generation;
        streaming = monitor;
        oversized = false;
        pending.clear();
        data.clear();
        diagnostic.clear();
        if (monitor) {
            live->setRowCount(0);
            gauges->monitor(true);
        }
        worker.start(QCoreApplication::applicationFilePath(), args);
        args.clear();
    }

    void stop() {
        if (stopping)
            return;
        stopping = true;
        events.removeAll(6);
        events.removeAll(7);
        events.removeAll(8);
        if (worker.state() == QProcess::NotRunning) {
            completed(false);
            return;
        }
        if (worker.state() == QProcess::Running)
            worker.terminate();
        QTimer::singleShot(350, this, [this, id = generation] {
            if (id == generation && stopping)
                worker.kill();
        });
    }
};
Form *form;
QApplication *app;
QByteArray message;
QStringList records;
QStringList summaries;
} // namespace

extern "C" {
void rs_init(const char *css, size_t n) {
    static int argc = 1;
    static char name[] = "roadscan";
    static char *argv[] = {name, nullptr};
    app = new QApplication(argc, argv);
    app->setStyleSheet(QString::fromUtf8(css, n));
    form = new Form;
    form->show();
}
int rs_confirm(const char *info, size_t n) {
    if (form->locked || form->worker.state() != QProcess::NotRunning ||
        !form->buttons[4]->isEnabled() || !form->events.isEmpty())
        return 0;
    QDialog dialog(form);
    dialog.setWindowTitle("Clear emission-related codes?");
    dialog.setMinimumWidth(520);
    auto *box = new QVBoxLayout(&dialog);
    box->addWidget(label(QString::fromUtf8(info, n), "notice"));
    auto *parked = new QCheckBox("Parked, engine off, ignition on", &dialog);
    box->addWidget(parked);
    auto *entry = new QLineEdit(&dialog);
    entry->setPlaceholderText("Type CLEAR to confirm");
    box->addWidget(entry);
    auto *row = new QHBoxLayout;
    auto *cancel = new QPushButton("Cancel");
    cancel->setDefault(true);
    auto *accept = new QPushButton("Clear codes");
    accept->setAutoDefault(false);
    accept->setEnabled(false);
    auto confirmed = [=] { return parked->isChecked() && entry->text() == "CLEAR"; };
    auto changed = [=] { accept->setEnabled(confirmed()); };
    QObject::connect(entry, &QLineEdit::textChanged, changed);
    QObject::connect(parked, &QCheckBox::toggled, changed);
    QObject::connect(cancel, &QPushButton::clicked, &dialog, &QDialog::reject);
    QObject::connect(accept, &QPushButton::clicked, &dialog, &QDialog::accept);
    row->addWidget(cancel);
    row->addWidget(accept);
    box->addLayout(row);
    if (dialog.exec() != QDialog::Accepted || !confirmed() || !form->isVisible() ||
        !form->events.isEmpty())
        return 0;
    form->locked = form->armed = true;
    form->setEnabled(false);
    return 1;
}
int rs_take_confirmation() {
    if (!form || !form->locked || !form->armed || !form->isVisible())
        return 0;
    form->armed = false;
    return 1;
}
void rs_finish_clear() {
    form->armed = false;
    form->events.clear();
    form->locked = false;
    form->setEnabled(true);
}
int rs_pump() {
    if (!form || !form->locked)
        return 0;
    app->processEvents();
    return 1;
}
void rs_shutdown() {
    delete form;
    form = nullptr;
    delete app;
}
int rs_event() {
    while (form->isVisible() && form->events.isEmpty())
        app->processEvents(QEventLoop::WaitForMoreEvents);
    if (!form->isVisible())
        return 0;
    int id = form->events.dequeue();
    message = (id == 8) ? form->diagnostic : form->data;
    return id;
}
size_t rs_message(char *out, size_t capacity) {
    if (capacity && capacity >= size_t(message.size()))
        memcpy(out, message.constData(), message.size());
    return message.size();
}
void rs_button(int id, const char *title, size_t n, int enabled) {
    form->buttons[id]->setText(QString::fromUtf8(title, n));
    form->buttons[id]->setEnabled(enabled);
}
void rs_label(int id, const char *value, size_t n) {
    QString text = QString::fromUtf8(value, n);
    if (id == 6)
        form->codes->setPlainText(text);
    else {
        form->labels[id]->setText(text);
        form->labels[id]->setToolTip(text.isEmpty() ? text : Qt::convertFromPlainText(text));
        if (id == 4)
            form->labels[id]->setVisible(!text.isEmpty());
    }
}
void rs_reset_gauges() { form->gauges->reset(); }
void rs_clear_rows() {
    form->live->setRowCount(0);
    form->gauges->begin();
}
void rs_finish_rows() {
    form->gauges->finish(form->live->rowCount() > 0);
    form->refreshAge();
    form->filterRows();
}
void rs_row(const char *key, size_t k, const char *val, size_t v, const char *unit, size_t u,
            int pid, int low, int high, const char *timestamp, size_t n) {
    auto observed = QDateTime::fromString(QString::fromUtf8(timestamp, n), Qt::ISODateWithMs);
    if (pid)
        form->gauges->add(pid, QString::fromUtf8(key, k), QString::fromUtf8(val, v),
                          QString::fromUtf8(unit, u), low, high, observed);
    auto *t = form->live;
    int i = t->rowCount();
    t->insertRow(i);
    t->setItem(i, 0, new QTableWidgetItem(QString::fromUtf8(key, k)));
    t->setItem(i, 1, new QTableWidgetItem(QString::fromUtf8(val, v)));
    t->setItem(i, 2, new QTableWidgetItem(QString::fromUtf8(unit, u)));
    auto *stamp =
        new QTableWidgetItem(observed.isValid() ? observed.toLocalTime().toString("HH:mm:ss.zzz")
                             : form->gauges->running ? "Unknown"
                                                     : "Scan");
    stamp->setData(Qt::UserRole, observed);
    if (observed.isValid())
        stamp->setToolTip(observed.toUTC().toString(Qt::ISODateWithMs));
    t->setItem(i, 3, stamp);
}
void rs_choices_clear() { form->picker->clear(); }
void rs_choice(const char *s, size_t n) { form->picker->addItem(QString::fromUtf8(s, n)); }
void rs_enable_picker(int on) { form->picker->setEnabled(on); }
int rs_selected() { return form->picker->currentIndex(); }
void rs_arg(const char *s, size_t n) { form->args.append(QString::fromUtf8(s, n)); }
void rs_start(int streaming) { form->start(streaming); }
int rs_signal(int slot) { return form->gauges->selected(slot); }
size_t rs_warning(char *out, size_t capacity) {
    if (!capacity)
        message = form->diagnostic;
    return rs_message(out, capacity);
}
void rs_stop() { form->stop(); }
void rs_record(const char *title, size_t n, const char *body, size_t len) {
    summaries.append(QString::fromUtf8(title, n));
    records.append(QString::fromUtf8(body, len));
}
int rs_preview(const char *report, size_t n) {
    QDialog dialog(form);
    dialog.setWindowTitle("Scan report • VIN masked");
    dialog.resize(700, 540);
    auto *layout = new QVBoxLayout(&dialog);
    auto *body = new QPlainTextEdit;
    body->setReadOnly(true);
    body->setPlainText(QString::fromUtf8(report, n));
    layout->addWidget(body);
    auto *save = new QPushButton("Save masked report…");
    QObject::connect(save, &QPushButton::clicked, &dialog, &QDialog::accept);
    layout->addWidget(save);
    if (dialog.exec() != QDialog::Accepted)
        return 0;
    message = QFileDialog::getSaveFileName(form, "Save masked report", "RoadScan-report.txt",
                                            "Text files (*.txt)").toUtf8();
    return !message.isEmpty();
}
int rs_history() {
    QDialog dialog(form);
    dialog.setWindowTitle("Scan history");
    dialog.resize(860, 560);
    auto *layout = new QVBoxLayout(&dialog);
    auto *picker = new QComboBox;
    auto *search = new QLineEdit;
    search->setPlaceholderText("Filter by date, vehicle, code or result");
    search->setAccessibleName("Filter scan history");
    picker->addItems(summaries);
    auto *body = new QPlainTextEdit;
    body->setReadOnly(true);
    QObject::connect(picker, &QComboBox::currentIndexChanged, body, [body, picker](int i) {
        body->setPlainText(
            records.value(picker->itemData(i).isValid() ? picker->itemData(i).toInt() : i));
    });
    body->setPlainText(records.value(0, "No saved scans."));
    QObject::connect(search, &QLineEdit::textChanged, picker, [picker, body](const QString &query) {
        picker->clear();
        for (int row = 0; row < records.size(); ++row) {
            if (summaries[row].contains(query, Qt::CaseInsensitive) ||
                records[row].contains(query, Qt::CaseInsensitive)) {
                picker->addItem(summaries[row], row);
            }
        }
        if (!picker->count())
            body->setPlainText("No matching scans.");
    });
    layout->addWidget(search);
    layout->addWidget(picker);
    layout->addWidget(body);
    auto *exportReport = new QPushButton("Preview masked report…");
    exportReport->setEnabled(!records.isEmpty());
    QObject::connect(picker, &QComboBox::currentIndexChanged, exportReport,
                     [exportReport](int index) { exportReport->setEnabled(index >= 0); });
    QObject::connect(exportReport, &QPushButton::clicked, &dialog, &QDialog::accept);
    layout->addWidget(exportReport);
    int selected = -1;
    if (dialog.exec() == QDialog::Accepted)
        selected = picker->currentData().isValid() ? picker->currentData().toInt() : picker->currentIndex();
    summaries.clear();
    records.clear();
    return selected;
}
}
