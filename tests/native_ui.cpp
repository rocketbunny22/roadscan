// Compiled into an isolated copy of the Qt bridge by native_ui.sh.
#include <algorithm>
#include <QElapsedTimer>
#include <QCheckBox>
#include <QLineEdit>
#include <cstdio>
#include <QFileInfo>

static void exercise_clear(const QByteArray &scenario) {
    static int step = 0;
    auto *scan = form->buttons[1];
    auto *clear = form->buttons[4];
    switch (step) {
    case 0:
        if (QApplication::platformName() != "offscreen" ||
            !form->picker->currentText().contains("/dev/pts/"))
            qFatal("Clear test requires an offscreen pseudo-terminal");
        if (clear->isEnabled() || !scan->isEnabled())
            qFatal("Clear available before initial scan");
        ++step;
        scan->click();
        break;
    case 1:
        if (!clear->isEnabled())
            return;
        if (!form->codes->toPlainText().contains("P0133"))
            qFatal("Clear enabled before the initial result");
        ++step;
        clear->click();
        break;
    case 2: {
        auto *dialog = QApplication::activeModalWidget();
        if (!dialog)
            return;
        auto *check = dialog->findChild<QCheckBox *>();
        auto *typed = dialog->findChild<QLineEdit *>();
        QPushButton *submit = nullptr;
        QPushButton *cancel = nullptr;
        for (auto *button : dialog->findChildren<QPushButton *>()) {
            if (button->text() == "Clear codes")
                submit = button;
            if (button->text() == "Cancel")
                cancel = button;
        }
        if (!check || !typed || !submit || !cancel || check->isChecked() || submit->isEnabled())
            qFatal("Missing or unsafe confirmation controls");
        typed->setText("CLEAR");
        if (submit->isEnabled())
            qFatal("Confirmation without the engine-off check");
        typed->setText("clear");
        check->setChecked(true);
        if (submit->isEnabled())
            qFatal("Incorrect confirmation accepted");
        ++step;
        if (scenario == "cancel") {
            cancel->click();
            return;
        }
        typed->setText("CLEAR");
        if (!submit->isEnabled())
            qFatal("Correct confirmation refused");
        submit->click();
        break;
    }
    case 3:
        // The clear operation pumps events while the controls are locked.
        if (!scan->isEnabled() || QApplication::activeModalWidget())
            return;
        if (scenario != "cancel" && clear->isEnabled())
            qFatal("Clear still armed after use");
        if (scenario == "success" && form->codes->toPlainText().contains("P0133"))
            qFatal("Dashboard still showing the old code");
        std::fprintf(stderr, "%s\n", qUtf8Printable(form->labels[5]->text()));
        ++step;
        form->close();
        break;
    }
}

static void exercise_delayed_batch() {
    const auto now = QDateTime::currentDateTimeUtc();
    const auto old = now.addSecs(-6).toString(Qt::ISODateWithMs).toUtf8();
    const auto recent = now.addSecs(-1).toString(Qt::ISODateWithMs).toUtf8();
    rs_clear_rows();
    rs_row("RPM", 3, "800", 3, "rpm", 3, 12, 0, 8000, old.constData(), old.size());
    rs_row("Speed", 5, "0", 1, "km/h", 4, 13, 0, 200, recent.constData(), recent.size());
    rs_finish_rows();
    if (!form->gauges->sensors[12].expired || form->gauges->sensors[13].expired ||
        form->live->item(0, 3)->text() != "Stale" || form->live->item(1, 3)->text() == "Stale" ||
        !form->gauges->stale.isActive() || !form->gauges->state->text().contains("Some stale"))
        qFatal("Delayed batch did not preserve per-signal freshness");
    form->refreshAge(now.addSecs(5));
    if (!form->gauges->sensors[13].expired || form->live->item(1, 3)->text() != "Stale" ||
        !form->gauges->state->text().startsWith("Stale") || form->gauges->stale.isActive())
        qFatal("Missing stale indicators");
}

static void exercise_text_only() {
    auto *panel = form->gauges;
    panel->reset();
    rs_clear_rows();
    rs_row("Fuel", 4, "Gasoline", 8, "", 0, 0, 0, 0, "", 0);
    rs_finish_rows();
    if (!panel->isVisible() || panel->count->isVisible() || !panel->state->isVisible())
        qFatal("Text-only scan lost its status or displayed an empty selector");
    panel->monitor(true);
    const auto now = QDateTime::currentDateTimeUtc();
    const auto stamp = now.toString(Qt::ISODateWithMs).toUtf8();
    rs_clear_rows();
    rs_row("Fuel", 4, "Gasoline", 8, "", 0, 0, 0, 0, stamp.constData(), stamp.size());
    rs_finish_rows();
    if (!panel->state->isVisible() || !panel->state->text().startsWith("Live"))
        qFatal("Text-only monitoring lost its live state");
    form->refreshAge(now.addSecs(6));
    if (!panel->state->text().startsWith("Stale") || form->live->item(0, 3)->text() != "Stale")
        qFatal("Text-only monitoring lost its stale state");
    panel->monitor(false);
    if (!panel->state->text().startsWith("Stopped"))
        qFatal("Text-only monitoring lost its stopped state");
}

static void exercise_history_filter() {
    rs_record("First", 5, "P0133", 5);
    rs_record("Second", 6, "P0300", 5);
    QTimer::singleShot(0, [] {
        auto *dialog = QApplication::activeModalWidget();
        auto *filter = dialog->findChild<QLineEdit *>();
        auto *preview = dialog->findChild<QPushButton *>();
        filter->setText("missing");
        if (preview->isEnabled())
            qFatal("Report enabled with no matching record");
        filter->setText("p0300");
        if (dialog->findChild<QPlainTextEdit *>()->toPlainText() != "P0300")
            qFatal("History filter showed the wrong record");
        preview->click();
    });
    if (rs_history() != 1 || !records.isEmpty())
        qFatal("Filtered history changed report identity or retained closed records");
}

static void exercise_dashboard() {
    auto *timer = new QTimer(qApp);
    QObject::connect(timer, &QTimer::timeout, [] {
        const auto scenario = qgetenv("ROADSCAN_TEST_CLEAR");
        if (!scenario.isEmpty()) {
            exercise_clear(scenario);
            return;
        }
        if (form->buttons[4]->isEnabled())
            qFatal("Clear available in demo mode");
        static int step = 0;
        static QElapsedTimer heartbeat;
        static QList<qint64> intervals;
        if (heartbeat.isValid()) {
            intervals.append(heartbeat.restart());
            if (intervals.last() > 250)
                std::fprintf(stderr, "Delayed heartbeat before step %d (%lldms)\n", step, intervals.last());
        } else {
            heartbeat.start();
        }
        auto *scan = form->buttons[1];
        auto *monitor = form->buttons[2];
        switch (step) {
        case 0:
            if (monitor->isEnabled() || !scan->isEnabled())
                qFatal("Unexpected starting state");
            scan->click();
            ++step;
            break;
        case 1:
            if (!monitor->isEnabled())
                return;
            if (form->live->rowCount() != 5 || !form->codes->toPlainText().contains("P0133"))
                qFatal("Scan result missing");
            form->labels[0]->setText("Demo vehicle"); // Keep identifiers out of screenshots.
            if (!form->gauges->isVisible() || form->gauges->sensors.size() != 4 ||
                form->gauges->choices[0]->currentData().toInt() != 12 ||
                form->gauges->sensors[12].samples.last() != 1726)
                qFatal("Missing numeric PID gauges");
            if (!form->codes->toPlainText().contains("PERMANENT") ||
                !form->picker->currentText().contains("Demo"))
                qFatal("Missing status grouping or offline notice");
            form->filter->setText("rpm");
            if (form->live->isRowHidden(2) || !form->live->isRowHidden(0))
                qFatal("Signal filter did not isolate RPM");
            form->filter->clear();
            if (form->gauges->count->currentData().toInt() != 4)
                qFatal("Expected four initial signals");
            monitor->click();
            ++step;
            break;
        case 2:
            if (form->live->rowCount() != 4)
                return;
            if (form->gauges->sensors[12].samples.size() < 9)
                return;
            if (!form->gauges->running || form->gauges->sensors[12].samples.first() != 1200 ||
                form->gauges->sensors[12].samples.last() <= 1200 ||
                form->gauges->choices[3]->currentData().toInt() != 4 ||
                form->gauges->choices[0]->isEnabled() ||
                !form->gauges->state->text().contains("Hz"))
                qFatal("Monitor failed to update, lock the selection or measure the rate");
            form->resize(1366, 768);
            if (form->height() > 768 || form->width() > 1366)
                qFatal("Dashboard exceeds laptop viewport");
            form->grab().save("dashboard.png");
            exercise_delayed_batch();
            monitor->click();
            ++step;
            break;
        case 3: {
            if (form->worker.state() != QProcess::NotRunning || !monitor->isEnabled())
                return;
            if (form->gauges->running)
                qFatal("Stale live indicator");
            form->gauges->begin();
            form->gauges->add(12, "RPM", "800", "rpm", 0, 8000);
            form->gauges->add(12, "RPM", "900", "rpm", 0, 8000);
            form->gauges->finish();
            if (!std::isnan(form->gauges->sensors[12].samples.last()) ||
                !std::isnan(form->gauges->sensors[13].samples.last()))
                qFatal("Missing or ambiguous PID left a stale reading");
            Sensor sample{};
            for (int i = 0; i < 70; ++i) {
                sample.values = {QString::number(i)};
                sample.commit();
            }
            if (sample.samples.size() != 60 || sample.samples.first() != 10)
                qFatal("Sensor window did not discard old samples");
            if (!form->buttons[5]->isEnabled()) qFatal("Report unavailable after demo scan");
            form->buttons[5]->click();
            step = 11;
            break;
        }
        case 11:
            if (auto *preview = QApplication::activeModalWidget()) {
                const auto text = preview->findChild<QPlainTextEdit *>()->toPlainText();
                if (!text.contains("VIN masked") || text.contains(QString(17, 'A')) ||
                    !text.contains("P0133") || !text.contains("1726"))
                    qFatal("Report does not reflect the original masked scan");
                preview->close();
                step = 12;
            }
            break;
        case 12:
            form->buttons[3]->click();
            step = 4;
            break;
        case 4:
            if (auto *dialog = QApplication::activeModalWidget()) {
                if (!dialog->findChild<QPlainTextEdit *>()->toPlainText().contains(
                        "No saved scans"))
                    qFatal("Demo wrote scan data");
                dialog->close();
                ++step;
            }
            break;
        case 5:
            if (QFileInfo::exists(qEnvironmentVariable("HOME") + "/.local/share/roadscan/scans.db"))
                qFatal("Demo history created a database");
            form->gauges->count->setCurrentIndex(0);
            form->gauges->choices[0]->setCurrentIndex(form->gauges->choices[0]->findData(13));
            monitor->click();
            ++step;
            break;
        case 6:
            if (!form->gauges->running || !form->live->rowCount())
                return;
            if (form->live->rowCount() != 1 || form->live->item(0, 0)->text() != "Vehicle speed")
                qFatal("Worker polled signals outside the selected subset");
            scan->click();
            ++step;
            break;
        case 7:
            if (form->gauges->running || !monitor->isEnabled())
                return;
            if (form->live->rowCount() != 5 || form->gauges->sensors[12].samples.last() != 1726)
                qFatal("Late monitor output overwrote subsequent scan");
            scan->click();
            scan->click();
            scan->click();
            ++step;
            break;
        case 8:
            if (form->labels[5]->text() != "Stopped.")
                return;
            if (form->worker.state() != QProcess::NotRunning || form->live->rowCount())
                qFatal("Cancellation left a running worker or leaked old data");
            exercise_text_only();
            exercise_history_filter();
            scan->click();
            ++step;
            break;
        case 9:
            if (!monitor->isEnabled())
                return;
            monitor->click();
            ++step;
            break;
        case 10:
            if (!form->gauges->running || !form->live->rowCount())
                return;
            std::sort(intervals.begin(), intervals.end());
            if (!intervals.isEmpty())
                std::fprintf(stderr, "Qt 25ms heartbeat n=%d p50=%lldms p95=%lldms max=%lldms\n",
                             int(intervals.size()), intervals[(intervals.size() - 1) / 2],
                             intervals[(95 * intervals.size() - 1) / 100], intervals.last());
            form->close();
            ++step;
        }
    });
    timer->start(25);
}
Q_COREAPP_STARTUP_FUNCTION(exercise_dashboard)
