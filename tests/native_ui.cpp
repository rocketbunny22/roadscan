// Compiled into an isolated copy of the Qt bridge by native_ui.sh.
#include <QCheckBox>
#include <QLineEdit>
#include <cstdio>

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
            form->grab().save("dashboard.png");
            form->live->setRowCount(0);
            monitor->click();
            ++step;
            break;
        case 2:
            if (form->live->rowCount() != 5)
                return;
            monitor->click();
            ++step;
            break;
        case 3:
            if (form->worker.state() != QProcess::NotRunning)
                return;
            form->buttons[3]->click();
            ++step;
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
            scan->click();
            scan->click();
            ++step;
            break;
        case 6:
            if (form->labels[5]->text() != "Stopped.")
                return;
            form->close();
        }
    });
    timer->start(25);
}
Q_COREAPP_STARTUP_FUNCTION(exercise_dashboard)
