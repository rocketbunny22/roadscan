// Qt objects never cross the ABI. Blood drives the event loop on the main thread.
#include <QApplication>
#include <QComboBox>
#include <QDialog>
#include <QCheckBox>
#include <QCloseEvent>
#include <QLineEdit>
#include <QHeaderView>
#include <QLabel>
#include <QPlainTextEdit>
#include <QProcess>
#include <QPushButton>
#include <QQueue>
#include <QTableWidget>
#include <QTimer>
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
    QPushButton *buttons[5];
    QLabel *labels[6];
    QTableWidget *live = table({"Sensor", "Value", "Unit"});
    QPlainTextEdit *codes = new QPlainTextEdit;
    QProcess worker;
    QQueue<int> events;
    QByteArray data;
    QStringList args;
    bool streaming = false;

    bool locked = false;
    bool armed = false;

    void closeEvent(QCloseEvent *event) override {
        if (locked)
            event->ignore();
        else
            QWidget::closeEvent(event);
    }

    Form() {
        setWindowTitle("RoadScan");
        resize(1050, 720);
        auto *layout = new QVBoxLayout(this);
        layout->setContentsMargins(26, 22, 26, 22);
        layout->setSpacing(16);
        auto *top = new QHBoxLayout;
        top->addWidget(label("RoadScan", "title"));
        top->addStretch();
        top->addWidget(label("OBD-II   /   DIAGNOSTICS", "badge"));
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
        auto *panes = new QHBoxLayout;
        auto *left = new QVBoxLayout;
        left->addWidget(label("Live data", "section"));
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
            if (streaming)
                while (worker.canReadLine()) {
                    data = worker.readLine();
                    if (!events.contains(6))
                        events.enqueue(6);
                }
        });
        connect(&worker, &QProcess::finished, this, [this](int rc, QProcess::ExitStatus end) {
            if (!streaming && rc == 0 && end == QProcess::NormalExit) {
                data = worker.readAllStandardOutput();
                events.enqueue(7);
            } else
                events.enqueue(8);
        });
        connect(&worker, &QProcess::errorOccurred, this, [this](QProcess::ProcessError err) {
            if (err == QProcess::FailedToStart)
                events.enqueue(8);
        });
    }
    void stop() {
        if (worker.state() != QProcess::NotRunning) {
            worker.kill();
            worker.waitForFinished();
        }
        events.removeAll(6);
        events.removeAll(7);
        events.removeAll(8);
        worker.readAllStandardError();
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
    form->stop();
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
    message = (id == 8) ? form->worker.readAllStandardError() : form->data;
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
        form->labels[id]->setToolTip(text);
        if (id == 4)
            form->labels[id]->setVisible(!text.isEmpty());
    }
}
void rs_clear_rows() { form->live->setRowCount(0); }
void rs_row(const char *key, size_t k, const char *val, size_t v, const char *unit, size_t u) {
    auto *t = form->live;
    int i = t->rowCount();
    t->insertRow(i);
    t->setItem(i, 0, new QTableWidgetItem(QString::fromUtf8(key, k)));
    t->setItem(i, 1, new QTableWidgetItem(QString::fromUtf8(val, v)));
    t->setItem(i, 2, new QTableWidgetItem(QString::fromUtf8(unit, u)));
}
void rs_choices_clear() { form->picker->clear(); }
void rs_choice(const char *s, size_t n) { form->picker->addItem(QString::fromUtf8(s, n)); }
void rs_enable_picker(int on) { form->picker->setEnabled(on); }
int rs_selected() { return form->picker->currentIndex(); }
void rs_arg(const char *s, size_t n) { form->args.append(QString::fromUtf8(s, n)); }
void rs_start(int streaming) {
    form->streaming = streaming;
    form->worker.start(app->applicationFilePath(), form->args);
    form->args.clear();
}
size_t rs_warning(char *out, size_t capacity) {
    if (!capacity)
        message = form->worker.readAllStandardError();
    return rs_message(out, capacity);
}
void rs_stop() { form->stop(); }
void rs_record(const char *title, size_t n, const char *body, size_t len) {
    summaries.append(QString::fromUtf8(title, n));
    records.append(QString::fromUtf8(body, len));
}
void rs_history() {
    QDialog dialog(form);
    dialog.setWindowTitle("Scan history");
    dialog.resize(860, 560);
    auto *layout = new QVBoxLayout(&dialog);
    auto *picker = new QComboBox;
    picker->addItems(summaries);
    auto *body = new QPlainTextEdit;
    body->setReadOnly(true);
    QObject::connect(picker, &QComboBox::currentIndexChanged, body,
                     [body](int i) { body->setPlainText(records.value(i)); });
    body->setPlainText(records.value(0, "No saved scans."));
    layout->addWidget(picker);
    layout->addWidget(body);
    dialog.exec();
    summaries.clear();
    records.clear();
}
}
