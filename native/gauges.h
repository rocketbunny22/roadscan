#pragma once
#include <QComboBox>
#include <QDateTime>
#include <QElapsedTimer>
#include <QMap>
#include <QFrame>
#include <QHBoxLayout>
#include <QLabel>
#include <QPainter>
#include <QPainterPath>
#include <QTimer>
#include <QVBoxLayout>
#include <cmath>
#include <limits>

namespace {
struct Sensor {
    QString name, unit;
    int low, high;
    QStringList values;
    QList<double> samples;
    QList<qint64> timestamps;
    QDateTime observed;
    bool expired = false;

    void commit() {
        bool ok = false;
        const double number = values.size() == 1 ? values.first().toDouble(&ok) : 0;
        expired = false;
        timestamps.append(observed.isValid() ? observed.toMSecsSinceEpoch()
                                             : QDateTime::currentMSecsSinceEpoch());
        // Multiple ECU readings have no stable source ID. Avoid inventing a single trace.
        samples.append(ok && std::isfinite(number) ? number
                                                   : std::numeric_limits<double>::quiet_NaN());
        if (samples.size() > 60) {
            samples.removeFirst();
            timestamps.removeFirst();
        }
    }
};

class Dial : public QWidget {
    QColor accent;
    Sensor sensor{};

  public:
    explicit Dial(QColor color) : accent(color) {
        setMinimumHeight(156);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    }
    void display(const Sensor &s) {
        sensor = s;
        setAccessibleName(s.name);
        setAccessibleDescription(s.expired ? "Stale" : s.values.join(", ") + " " + s.unit);
        update();
    }
    void paintEvent(QPaintEvent *) override {
        if (sensor.samples.isEmpty())
            return;
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const QColor muted("#a5bac9");
        const double last = sensor.samples.last();
        const bool present = std::isfinite(last) && !sensor.expired;
        const double radius = qMin((width() - 42) / 2., (height() - 55) / 1.72);
        const QPointF center(width() / 2., radius + 9);
        QRectF face(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius);
        const double ratio =
            present ? qBound(0., (last - sensor.low) / (sensor.high - sensor.low), 1.) : 0.;
        auto polar = [&](double fraction, double r) {
            double angle = (150 + fraction * 240) * 3.14159265359 / 180.;
            return center + QPointF(r * std::cos(angle), r * std::sin(angle));
        };
        p.setPen(QPen(QColor("#334958"), 8, Qt::SolidLine, Qt::RoundCap));
        p.drawArc(face, 210 * 16, -240 * 16);
        if (present) {
            p.setPen(QPen(accent, 8, Qt::SolidLine, Qt::RoundCap));
            p.drawArc(face, 210 * 16, -qRound(240 * 16 * ratio));
            p.setPen(Qt::NoPen);
            p.setBrush(Qt::white);
            p.drawEllipse(polar(ratio, radius), 3, 3);
        }
        p.setPen(QPen(muted, 1));
        for (int i = 0; i <= 20; ++i)
            p.drawLine(polar(i / 20., radius - 8), polar(i / 20., radius - (i % 5 ? 11 : 15)));
        auto text = [&](QRectF rect, QString value, QColor color, int size, bool bold = false) {
            auto f = font();
            f.setBold(bold);
            f.setPixelSize(size);
            while (size > 11 && QFontMetrics(f).horizontalAdvance(value) > rect.width())
                f.setPixelSize(--size);
            p.setFont(f);
            p.setPen(color);
            p.drawText(rect, Qt::AlignCenter, value);
        };
        QString value = sensor.expired            ? "Stale"
                        : present                 ? sensor.values.first()
                        : sensor.values.isEmpty() ? "—"
                                                  : "Multiple";
        if (value.endsWith(".0"))
            value.chop(2);
        text({center.x() - radius + 14, center.y() - 20, 2 * radius - 28, 34}, value, Qt::white, 27,
             true);
        text({0, center.y() + 11, double(width()), 18},
             sensor.expired            ? "Waiting"
             : present                 ? sensor.unit
             : sensor.values.isEmpty() ? "No reading"
                                       : "See table",
             accent, 13);
        for (int i = 0; i < 2; ++i) {
            auto point = polar(i, radius);
            text({point.x() - 23, point.y() + 5, 46, 16},
                 QString::number(i ? sensor.high : sensor.low), muted, 11);
        }

        double low = INFINITY, high = -INFINITY;
        for (double v : sensor.samples)
            if (std::isfinite(v)) {
                low = qMin(low, v);
                high = qMax(high, v);
            }
        if (!std::isfinite(low))
            return;
        const double baseline = height() - 21;
        QPainterPath line;
        bool gap = true;
        QPointF point;
        for (int i = 0; i < sensor.samples.size(); ++i) {
            double v = sensor.samples[i];
            if (!std::isfinite(v)) {
                gap = true;
                continue;
            }
            // Use sample times, not the nominal poll sleep. Never bridge a stale interval.
            if (i && (sensor.timestamps[i] - sensor.timestamps[i - 1] > 5000 ||
                      sensor.timestamps[i] < sensor.timestamps[i - 1]))
                gap = true;
            const auto span = sensor.timestamps.last() - sensor.timestamps.first();
            const double fraction =
                span > 0
                    ? qBound(0., double(sensor.timestamps[i] - sensor.timestamps.first()) / span,
                             1.)
                    : 1.;
            double x = 6 + fraction * (width() - 12.);
            point = {x, baseline - (low == high ? 7 : 14 * (v - low) / (high - low))};
            if (gap)
                line.moveTo(point);
            else
                line.lineTo(point);
            gap = false;
        }
        p.setBrush(Qt::NoBrush);
        p.setPen(QPen(accent, 1.8));
        p.drawPath(line);
        if (present) {
            p.setBrush(accent);
            p.drawEllipse(point, 2, 2);
        }
        text({0, baseline + 3, double(width()), 18},
             QString("MIN  %1      MAX  %2").arg(low).arg(high), muted, 11);
    }
};

struct Gauges : QWidget {
    QMap<int, Sensor> sensors;
    QList<QComboBox *> choices;
    QList<Dial *> dials;
    QLabel *state = new QLabel;
    QTimer stale;
    QElapsedTimer elapsed;
    QList<qint64> arrivals;
    QComboBox *count = new QComboBox;
    QString updated, rate;
    bool running = false;

    Gauges() {
        auto *column = new QVBoxLayout(this);
        column->setContentsMargins(0, 0, 0, 0);
        auto *heading = new QHBoxLayout;
        auto *title = new QLabel("PID dashboard");
        title->setObjectName("section");
        heading->addWidget(title);
        count->setAccessibleName("Number of gauges to monitor");
        count->setToolTip("Select up to four signals before starting live monitoring");
        heading->addWidget(count);
        connect(count, &QComboBox::currentIndexChanged, this, [this] {
            for (int i = 0; i < choices.size(); ++i)
                choices[i]->parentWidget()->setVisible(i < count->currentData().toInt());
        });
        heading->addStretch();
        state->setObjectName("caption");
        heading->addWidget(state);
        column->addLayout(heading);
        auto *row = new QHBoxLayout;
        column->addLayout(row);
        for (auto color : {"#72e0be", "#78bcff", "#ffc080", "#b9a2ff"}) {
            auto *card = new QFrame;
            card->setObjectName("gauge");
            auto *box = new QVBoxLayout(card);
            box->setContentsMargins(8, 5, 8, 6);
            box->setSpacing(2);
            auto *select = new QComboBox;
            select->setObjectName("sensor");
            select->setAccessibleName("Gauge sensor");
            select->setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
            auto *dial = new Dial(QColor(color));
            choices.append(select);
            dials.append(dial);
            box->addWidget(select);
            box->addWidget(dial);
            row->addWidget(card, 1);
            connect(select, &QComboBox::currentIndexChanged, this, [this, select, dial] {
                int pid = select->currentData().toInt();
                if (sensors.contains(pid))
                    dial->display(sensors.value(pid));
                select->setToolTip(sensors.value(pid).name);
            });
        }
        stale.setSingleShot(true);
        stale.setTimerType(Qt::PreciseTimer);
        hide();
    }
    int selected(int index) const {
        if (index < 0 || index >= choices.size() || index >= count->currentData().toInt())
            return 0;
        return choices[index]->currentData().toInt();
    }
    void reset() {
        count->clear();
        stale.stop();
        sensors.clear();
        for (auto *choice : choices)
            choice->clear();
        hide();
    }
    void begin() {
        for (auto &s : sensors) {
            s.values.clear();
            s.observed = {};
        }
    }
    void add(int pid, QString name, QString value, QString unit, int low, int high,
             QDateTime observed = {}) {
        if (!sensors.contains(pid)) {
            sensors.insert(pid, Sensor{name, unit, low, high, {}, {}, {}, {}});
            QString id = QString::number(pid, 16).rightJustified(2, '0').toUpper();
            const QString caption = pid == 4 ? "Engine load" : pid == 5 ? "Coolant" : name;
            for (auto *choice : choices) {
                choice->addItem(id + "   " + caption, pid);
                choice->setItemData(choice->count() - 1, name, Qt::ToolTipRole);
            }
        }
        sensors[pid].values.append(value);
        sensors[pid].observed = observed;
    }
    void monitor(bool active) {
        stale.stop();
        running = active;
        count->setEnabled(!active);
        for (auto *choice : choices)
            choice->setEnabled(!active);
        if (active) {
            updated.clear();
            arrivals.clear();
            elapsed.start();
            for (auto &s : sensors) {
                s.samples.clear();
                s.timestamps.clear();
                s.values.clear();
            }
            for (auto *dial : dials)
                dial->display(Sensor{});
            state->setText("Waiting for first sample…");
        } else
            state->setText(updated.isEmpty() ? "Stopped   ·   No samples"
                                             : "Stopped   ·   Last update " + updated);
    }
    void finish(bool hasRows = false) {
        for (auto &s : sensors)
            s.commit();
        QList<int> order;
        for (int id : {12, 13, 5, 4})
            if (sensors.contains(id))
                order.append(id);
        for (int id : sensors.keys())
            if (!order.contains(id))
                order.append(id);
        if (count->count() != qMin(4, int(order.size()))) {
            count->clear();
            for (int i = 1; i <= qMin(4, int(order.size())); ++i)
                count->addItem(i == 1 ? "1 signal" : QString("%1 signals").arg(i), i);
            count->setCurrentIndex(count->count() - 1);
        }
        for (int i = 0; i < choices.size(); ++i) {
            auto *choice = choices[i];
            auto *panel = choice->parentWidget();
            if (i >= order.size()) {
                panel->hide();
                continue;
            }
            if (isHidden())
                choice->setCurrentIndex(choice->findData(order[i]));
            panel->setVisible(i < count->currentData().toInt());
            const auto &sensor = sensors[choice->currentData().toInt()];
            choice->setToolTip(sensor.name);
            dials[i]->display(sensor);
        }
        count->setVisible(!sensors.isEmpty());
        setVisible(running || hasRows || !sensors.isEmpty());
        updated = QTime::currentTime().toString("HH:mm:ss");
        if (running) {
            arrivals.append(elapsed.elapsed());
            if (arrivals.size() > 10)
                arrivals.removeFirst();
            auto period = arrivals.last() - arrivals.first();
            rate =
                period > 0
                    ? QString::number(1000.0 * (arrivals.size() - 1) / period, 'f', 2) + " Hz"
                    : "Measuring…";
        } else {
            state->setText("Scan   ·   " + updated +
                           (sensors.isEmpty() ? "   /   Table only" : "   /   Choose signals, then Monitor live"));
        }
    }
};
} // namespace
