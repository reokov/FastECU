#include "flash_ecu_subaru_hitachi_sh72543r_can.h"
#include "hitachi_sh7254r_reply.h"
#include "rom_checksum_profile.h"
#include "../page_write_retry.h"
#include "serial_port_actions.h"
#include <QScopedValueRollback>
#include <QCloseEvent>
#include <QPushButton>

//QT_CHARTS_USE_NAMESPACE

FlashEcuSubaruHitachiSH72543rCan::FlashEcuSubaruHitachiSH72543rCan(SerialPortActions *serial, FileActions::EcuCalDefStructure *ecuCalDef, QString cmd_type, QWidget *parent, bool requireSh7059CalIdMatch)
    : QDialog(parent)
    , ecuCalDef(ecuCalDef)
    , cmd_type(cmd_type)
    , require_sh7059_cal_id_match(requireSh7059CalIdMatch)
    , ui(new Ui::EcuOperationsWindow)
{
    ui->setupUi(this);

    if (cmd_type == "write")
        this->setWindowTitle("Write ROM " + ecuCalDef->FileName + " to ECU");
    else if (cmd_type == "read")
        this->setWindowTitle("Read ROM from ECU");

    this->serial = serial;
}

void FlashEcuSubaruHitachiSH72543rCan::run()
{
    // Prevent main-window commands while this dialog owns the transport.
    // Keep cancellation at request boundaries, not in the middle of IPC.
#if defined(_WIN32)
    SerialPortActions::ResponsiveJ2534Wait responsiveWait(*serial);
#endif
    setWindowModality(Qt::ApplicationModal);
    ui->stopButton->hide();
    ui->stopButton->setAutoDefault(false);
    ui->vBattLabel->setText(tr("Battery: --"));
    close_button = new QPushButton(tr("Close"), this);
    close_button->setAutoDefault(false);
    close_button->setDefault(false);
    ui->horizontalLayout->insertWidget(0, close_button);
    connect(close_button, &QPushButton::clicked, this, &QDialog::reject);
    this->show();

    if (cmd_type != "read" && cmd_type != "write")
    {
        emit LOG_E("Operation '" + cmd_type + "' is not supported with this flash method", true, true);
        QMessageBox::warning(this, tr("ECU Operation"), "Operation '" + cmd_type + "' is not supported with this flash method!");
        if (!kill_process) exec();
        return;
    }

    set_progressbar_value(0);

    mcu_type_string = ecuCalDef->McuType;
    mcu_type_index = 0;

    while (flashdevices[mcu_type_index].name != 0)
    {
        if (flashdevices[mcu_type_index].name == mcu_type_string)
            break;
        mcu_type_index++;
    }
    const bool sh7059 = mcu_type_string == "SH7059_HITACHI";
    if (!flashdevices[mcu_type_index].name ||
        (mcu_type_string != "SH72543R" && mcu_type_string != "SH72544R" && !sh7059) ||
        (sh7059 != (ecuCalDef->FlashMethod == "sub_ecu_hitachi_sh7059_can")))
    {
        emit LOG_E("Unsupported Hitachi memory model", true, true);
        if (!kill_process) exec();
        return;
    }
    if (sh7059 && cmd_type == "write")
    {
        if (!rom_checksum_profile::supportedSh7059Image(ecuCalDef->FullRomData.constData(),
                std::size_t(ecuCalDef->FullRomData.size())))
        {
            emit LOG_E("SH7059 requires a complete, checksum-valid ROM image. Write cancelled.", true, true);
            if (!kill_process) exec();
            return;
        }
        if (QMessageBox::question(this, tr("Experimental Hitachi SH7059"),
            tr("This SH7059 write path is not yet hardware-validated. Use only a controlled bench, after a successful Read and backup, with a known compatible image and recovery provision. Continue?"),
            QMessageBox::Yes | QMessageBox::Cancel, QMessageBox::Cancel) != QMessageBox::Yes)
        {
            emit LOG_D("Operation canceled", true, true);
            if (!kill_process) exec();
            return;
        }
    }
    QString mcu_name = flashdevices[mcu_type_index].name;
    emit LOG_D("MCU type: " + mcu_name + " " + mcu_type_string + " and index: " + QString::number(mcu_type_index), true, true);

    kernel = ecuCalDef->Kernel;
    flash_method = ecuCalDef->FlashMethod;

    if (cmd_type == "read")
    {
        bool ok = false;
        int value = qEnvironmentVariableIntValue("FASTECU_HITACHI_READ_TIMEOUT_MS", &ok);
        if (ok && value >= 100 && value <= 30000) read_timeout_ms = value;
        value = qEnvironmentVariableIntValue("FASTECU_HITACHI_PENDING_TIMEOUT_MS", &ok);
        if (ok && value >= 1000 && value <= 60000) read_pending_ms = value;
        emit LOG_I(QString("Hitachi read timeout: %1 ms; pending budget: %2 ms")
                   .arg(read_timeout_ms).arg(read_pending_ms), true, true);
        emit LOG_I("Read memory with flashmethod '" + flash_method + "' and kernel '" + ecuCalDef->Kernel + "'", true, true);
    }
    else if (cmd_type == "write")
    {
        emit LOG_I("Write memory with flashmethod '" + flash_method + "' and kernel '" + ecuCalDef->Kernel + "'", true, true);
    }

    if (!serial->isDirectConnection())
        emit LOG_W("Remote transport cannot confirm adapter-level send status.", true, true);
#if !defined(_WIN32)
    else
        emit LOG_W("Legacy Linux OpenPort transport cannot confirm adapter-level send status.", true, true);
#endif

    if (cmd_type == "read")
    {
        read_button = new QPushButton(tr("Read ROM"), this);
        ident_button = new QPushButton(tr("Read ident."), this);
        for (auto *button : {read_button, ident_button})
        {
            button->setAutoDefault(false);
            button->setDefault(false);
        }
        ui->horizontalLayout->insertWidget(0, read_button);
        ui->horizontalLayout->insertWidget(1, ident_button);
        connect(read_button, &QPushButton::clicked, this, [this] { run_action(false); });
        connect(ident_button, &QPushButton::clicked, this, [this] { run_action(true); });
        emit LOG_I("Turn ignition ON, then select an operation.", true, true);
    }
    set_operation_busy(false);
    if (cmd_type == "write" && !kill_process)
        run_action(false);
    // The operation object is stack-owned by MainWindow. Keep it alive until
    // the operator explicitly closes the log; never close on completion.
    if (!kill_process)
        exec();
}

bool FlashEcuSubaruHitachiSH72543rCan::open_connection()
{
    const bool configured = serial->set_is_iso14230_connection(false) &&
        serial->set_add_iso14230_header(false) && serial->set_add_ssm_header(false) &&
        serial->set_add_iso9141_header(false) && serial->set_is_can_connection(false) &&
        serial->set_is_iso15765_connection(true) && serial->set_is_29_bit_id(false) &&
        serial->set_can_speed("500000") && serial->set_iso15765_source_address(0x7E0) &&
        serial->set_iso15765_destination_address(0x7E8);
    if (!configured)
    {
        emit LOG_E("Cannot configure Hitachi ISO15765 transport.", true, true);
        return false;
    }
    serial->set_read_vbatt(false);
    // Checked sends require the device/channel state recorded by checked
    // acquisition. Legacy open_serial_port() does not set these flags.
    QString transportError;
    bool opened;
    if (serial->isDirectConnection())
        opened = serial->open_serial_port_checked(transportError);
    else
    {
        const QString port = serial->open_serial_port();
        opened = !port.isEmpty() && serial->is_serial_port_open();
        if (!opened)
            transportError = tr("Remote interface did not open.");
    }
    if (!opened)
    {
        const QString message = tr("Cannot open Hitachi transport: ") + transportError;
        emit LOG_E(message, true, true);
        QMessageBox::warning(this, tr("ECU Operation"), message);
        return false;
    }
    return true;
}

void FlashEcuSubaruHitachiSH72543rCan::close_connection()
{
    const bool released = serial->isDirectConnection()
        ? serial->release_serial_port_checked()
        : serial->reset_connection() && !serial->is_serial_port_open();
    if (!released)
    {
        transport_unusable = true;
        emit LOG_E("Hitachi transport release failed. Close the window and resolve the adapter error before another operation.", true, true);
    }
}

void FlashEcuSubaruHitachiSH72543rCan::set_operation_busy(bool busy)
{
    operation_active = busy;
    if (read_button)
        read_button->setEnabled(!busy && !transport_unusable && ecuCalDef->FullRomData.isEmpty());
    if (ident_button)
        ident_button->setEnabled(!busy && !transport_unusable);
    close_button->setEnabled(!busy);
    ui->stopButton->setText(tr("Stop"));
    ui->stopButton->setEnabled(busy && cmd_type == "read");
    ui->stopButton->setVisible(busy && cmd_type == "read");
}

void FlashEcuSubaruHitachiSH72543rCan::run_action(bool identify)
{
    if (operation_active || transport_unusable || (identify && cmd_type != "read") ||
        (!identify && cmd_type == "read" && !ecuCalDef->FullRomData.isEmpty()))
        return;
    kill_process = false;
    kernel_alive = false;
    sh7059_identity_confirmed = false;
    sh7059_cal_id.clear();
    read_cleanup_ok = true;
    set_operation_busy(true);
    if (!identify)
        set_progressbar_value(0);
    if (!kill_process && open_connection())
    {
        // Sample voltage once before any ECU exchange; no background poll
        // may compete with the operation or the retained log window.
        if (!kill_process && serial->isDirectConnection() &&
            serial->get_use_openport2_adapter() && !serial->get_is_comm_busy())
        {
            const auto millivolts = serial->read_vbatt();
            ui->vBattLabel->setText(millivolts > 1000
                ? QString("Battery: %1 V").arg(millivolts / 1000.0, 0, 'f', 3)
                : tr("Battery: --"));
        }
        if (!kill_process)
        {
            if (identify)
                read_identifiers();
            else
            {
                const int ret = cmd_type == "write"
                    ? QMessageBox::warning(this, tr("Connecting to ECU"),
                        tr("Turn ignition ON and press OK to start initializing connection to ECU"),
                        QMessageBox::Ok | QMessageBox::Cancel, QMessageBox::Ok)
                    : QMessageBox::Ok;
                execute_operation(ret);
            }
        }
        close_connection();
    }
    emit external_logger("Finished");
    kill_process = false;
    set_operation_busy(false);
}

void FlashEcuSubaruHitachiSH72543rCan::read_identifiers()
{
    using namespace HitachiSh7254rReply;
    bool unresolved = false;
    int valid = 0;
    auto request = [&](const char *name, const char *hex, uint8_t service,
                       std::initializer_list<uint8_t> prefix, int exactSize) -> QByteArray {
        if (kill_process || unresolved || !serial->is_serial_port_open())
            return {};
        emit LOG_I(QString("Requesting ") + name, true, true);
        if (!send_checked_frame(QByteArray::fromHex(hex)))
        {
            unresolved = true;
            return {};
        }
        QByteArray response;
        QElapsedTimer timer;
        timer.start();
        bool pending = false;
        const auto status = wait(response, service, prefix, exactSize,
            read_timeout_ms, read_pending_ms,
            [&](int ms) {
                const QByteArray frame = serial->read_serial_data(static_cast<uint16_t>(ms));
                const auto kind = classify(frame, service, prefix, exactSize);
                if (kind == Result::Pending) pending = true;
                else if (kind == Result::Positive || kind == Result::Negative) pending = false;
                return frame;
            }, [&] { return timer.elapsed(); }, [&] { return kill_process; });
        if (status == Result::Positive)
            return response;
        unresolved = pending;
        emit LOG_W(QString(name) + (pending ? ": unresolved Response Pending; remaining queries cancelled." : ": no valid response."), true, true);
        return {};
    };
    auto log_value = [&](const char *name, const QString &value) {
        if (value.isEmpty())
            emit LOG_W(QString(name) + ": unavailable or invalid.", true, true);
        else
        {
            emit LOG_I(QString(name) + ": [" + value + "]", true, true);
            ++valid;
        }
    };
    auto text_field = [](const QByteArray &field, bool allowPadding) -> QString {
        QByteArray text = field;
        if (text.isEmpty()) return {};
        for (int i = 0; i < text.size(); ++i)
        {
            const auto c = static_cast<unsigned char>(text.at(i));
            if (allowPadding && c == 0) text[i] = ' ';
            else if (c < 0x20 || c > 0x7E) return {};
        }
        return QString::fromLatin1(text).trimmed();
    };
    auto response = request("ECU ID", "000007E0AA", 0xAA, {0xEA}, 0);
    QByteArray ecuId = response.size() >= 13 ? response.mid(8, 5) : QByteArray();
    if (ecuId == QByteArray::fromHex("0000000000") || ecuId == QByteArray::fromHex("FFFFFFFFFF")) ecuId.clear();
    log_value("ECU ID", QString::fromLatin1(ecuId.toHex().toUpper()));
    response = request("VIN", "000007E00902", 0x09, {0x49, 0x02, 0x01}, 24);
    log_value("VIN", text_field(response.mid(7, 17), false));
    response = request("CAL ID", "000007E00904", 0x09, {0x49, 0x04, 0x01}, 23);
    log_value("CAL ID", text_field(response.mid(7, 16), true));
    response = request("ECU Desc", "000007E022F197", 0x22, {0x62, 0xF1, 0x97}, 39);
    log_value("ECU Desc", text_field(response.mid(7, 32), true));
    response = request("CVN", "000007E00906", 0x09, {0x49, 0x06, 0x01}, 11);
    log_value("CVN", QString::fromLatin1(response.mid(7, 4).toHex().toUpper()));
    const QString summary = QString("Identification: %1/5 valid responses").arg(valid);
    if (valid == 5) emit LOG_I(summary, true, true);
    else emit LOG_W(summary, true, true);
    // Standalone identification never changes the loaded image or its filename.
}

void FlashEcuSubaruHitachiSH72543rCan::execute_operation(int ret)
{
    int result = STATUS_ERROR;
    switch (ret)
    {
        case QMessageBox::Ok:
        {
            if (!kill_process) {
                QScopedValueRollback<bool> writing(write_in_progress, cmd_type == "write");
                emit LOG_I("Connecting to Subaru ECU Hitachi CAN bootloader, please wait...", true, true);
                result = connect_bootloader();

                if (result == STATUS_SUCCESS)
                {
                    if (cmd_type == "read")
                    {
                        emit LOG_I("Reading ROM from ECU Subaru using CAN", true, true);
                        result = read_mem(flashdevices[mcu_type_index].fblocks[0].start, flashdevices[mcu_type_index].romsize);
                    }
                    else if (cmd_type == "write")
                    {
                        if (kernel_alive && QMessageBox::question(this, tr("Recovery confirmation"),
                            tr("The on-board programming kernel is active. Continue the existing recovery write using the selected ROM? Verify ECU and image compatibility first."),
                            QMessageBox::Yes | QMessageBox::Cancel, QMessageBox::Cancel) != QMessageBox::Yes)
                        {
                            emit LOG_W("Recovery write not confirmed; no erase requested.", true, true);
                            result = STATUS_ERROR;
                        }
                        else {
                            emit LOG_I("Writing ROM to ECU Subaru using CAN", true, true);
                            result = write_mem();
                        }
                    }
                }
            }
            if (result != STATUS_SUCCESS) emit LOG_E("Hitachi operation failed or cancelled.", true, true);

            if (result == STATUS_SUCCESS)
            {
                if (cmd_type == "read") {
                    QString message = tr("Selected ROM range read completely. Physical ECU flash size has not been independently verified.");
                    if (!read_cleanup_ok) {
                        message += tr("\nDiagnostic session cleanup was not confirmed. Check ECU state.");
                        QMessageBox::warning(this, tr("Read ROM"), message);
                    } else {
                        QMessageBox::information(this, tr("Read ROM"), message);
                    }
                } else {
                    // Programming has succeeded. The operator's response only confirms
                    // ignition handling; it cannot change the programming result.
                    QScopedValueRollback<bool> awaitingIgnition(write_in_progress, true);
                    const int confirmation = QMessageBox::information(this, tr("ECU Operation"),
                        tr("Programming completed successfully.\nECU checksum verified.\nPlease turn the ignition OFF, then press OK."),
                        QMessageBox::Ok | QMessageBox::Cancel, QMessageBox::Cancel);
                    if (confirmation == QMessageBox::Ok)
                        emit LOG_I("Operator confirmed ignition OFF. ECU startup has not been verified.", true, true);
                    else
                        emit LOG_W("Ignition OFF not confirmed. ECU checksum verified; ECU startup has not been verified.", true, true);
                }
            }
            else
            {
                QMessageBox::warning(this, tr("ECU Operation"), "ECU operation failed. See the log above for details.");
            }
            break;
        }
        case QMessageBox::Cancel:
            emit LOG_D("Operation canceled", true, true);
            break;
        default:
            QMessageBox::warning(this, tr("Connecting to ECU"), "Unknown operation selected!");
            emit LOG_D("Unknown operation selected!", true, true);
            break;
    }
}

FlashEcuSubaruHitachiSH72543rCan::~FlashEcuSubaruHitachiSH72543rCan()
{
    delete ui;
}

void FlashEcuSubaruHitachiSH72543rCan::closeEvent(QCloseEvent *event)
{
    if (write_in_progress || (operation_active && cmd_type == "write")) {
        event->ignore();
        emit LOG_W("Cannot close while Hitachi programming is in progress.", true, true);
        return;
    }
    kill_process = true;
    if (operation_active) {
        event->ignore();
        return;
    }
    QDialog::closeEvent(event);
}

void FlashEcuSubaruHitachiSH72543rCan::reject()
{
    if (write_in_progress || (operation_active && cmd_type == "write")) return;
    kill_process = true;
    if (!operation_active) QDialog::reject();
}

/*
 * Connect to Subaru TCU Hitachi CAN bootloader
 *
 * @return success
 */
int FlashEcuSubaruHitachiSH72543rCan::connect_bootloader()
{
    QByteArray output;
    QByteArray received;
    QByteArray seed;
    QByteArray seed_key;

    QString ecuid;
    QString calid;

    if (!serial->is_serial_port_open())
    {
        emit LOG_I("ERROR: Serial port is not open.", true, true);
        return STATUS_ERROR;
    }

    // The experimental SH7059 candidate uses normal identified access only.
    // In particular, do not probe or start the existing SH7254R recovery path.
    if (flashdevices[mcu_type_index].romsize == 0x180000)
        return identify_sh7059();

    /*
     * The probe is the write's RequestDownload (34 04 33 + window), not B7. The ECU is in one of three states:
     *  - the application: 34 needs the programming session and the key, so it is refused and nothing changes;
     *  - the on-board kernel in RAM (a write failed, the power stayed on): it answers 74 20 01 04 and only sets the window;
     *  - the boot loop (a write failed and the ECU was power-cycled: the application markers at 0x6000 / 0x1FFFF2 are
     *    missing, so the application is not started): it answers nothing but a 34, takes that one without session or key,
     *    copies the kernel to RAM and jumps into it, which answers 74 20 01 04. B7 gets no answer there.
     * (Read from the LF79100P / LF79002P / LF78001H / LF75300H boot code.)
     */
    // Read must not probe or activate the programming kernel.
    if (cmd_type == "write")
    {
        emit LOG_I("Checking if OBK is already running...", true, true);
        output = request_download_message();
        if (output.isEmpty()) return STATUS_ERROR;
        using HitachiSh7254rReply::Result;
        const auto probe = programming_exchange(output, received, 0x34, {0x74, 0x20, 0x01, 0x04}, 0, 50);
        if (probe == Result::Positive) {
            emit LOG_I("OBK is active", true, true);
            kernel_alive = true;
            return STATUS_SUCCESS;
        }
        if (probe == Result::TransportError || probe == Result::Invalid || probe == Result::Cancelled) {
            emit LOG_E("Programming kernel state is uncertain; write cancelled.", true, true);
            return STATUS_ERROR;
        }

        emit LOG_I("OBK not active, initialising ECU...", true, true);
    }
    else
        emit LOG_I("Reading ECU identification without a programming probe.", true, true);

    // Identification is informational, not programming admission. Keep the
    // existing diagnostic requests, but stop if a read send fails or is cancelled.
    const bool reading = cmd_type == "read";
    const auto send_info = [&](const QByteArray &request) {
        return send_checked_frame(request);
    };
    const auto receive_info = [&]() {
        QByteArray frame = serial->read_serial_data(reading ? read_timeout_ms : serial_read_timeout);
        if (frame.size() < 5 ||
            uint8_t(frame.at(0)) != 0 || uint8_t(frame.at(1)) != 0 ||
            uint8_t(frame.at(2)) != 7 || uint8_t(frame.at(3)) != 0xE8)
            return QByteArray();
        return frame;
    };

    emit LOG_I("Requesting ECU ID", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0xAA);

    if (!send_info(output)) return STATUS_ERROR;
    
    delay(50);
    received = receive_info();
    if (received.length() >= 13)
    {
        if ((uint8_t)received.at(4) == 0xEA)
        {
            QByteArray response = received;
            response.remove(0, 8);
            response.remove(5, response.length()-5);
            
            QString ecuid;
            for (int i = 0; i < 5; i++)
                ecuid.append(QString("%1").arg((uint8_t)response.at(i),2,16,QLatin1Char('0')).toUpper());
            emit LOG_I("ECU ID: " + ecuid, true, true);
            if (cmd_type == "read")
                ecuCalDef->RomId = ecuid + "_";
        }
        else
        {
            emit LOG_E("Wrong response from ECU: " + FileActions::parse_nrc_message(received.mid(4, received.length()-1)), true, true);
            
        }
    }
    else
    {
        emit LOG_E("No valid response from ECU", true, true);
        
    }

    emit LOG_I("Requesting VIN", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x09);
    output.append((uint8_t)0x02);
    if (!send_info(output)) return STATUS_ERROR;
    
    delay(50);
    received = receive_info();
    if (received.length() > 5)
    {
        if ((uint8_t)received.at(4) == 0x49 && (uint8_t)received.at(5) == 0x02)
        {
            QByteArray response = received;
            response.remove(0, 7);
            
            emit LOG_I("VIN: " + response, true, true);
        }
        else
        {
            emit LOG_E("Wrong response from ECU: " + FileActions::parse_nrc_message(received.mid(4, received.length()-1)), true, true);
            
        }
    }
    else
    {
        emit LOG_E("No valid response from ECU", true, true);
        
    }

    emit LOG_I("Requesting CAL ID...", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x09);
    output.append((uint8_t)0x04);
    if (!send_info(output)) return STATUS_ERROR;
    
    delay(50);
    received = receive_info();
    if (received.length() > 5)
    {
        if ((uint8_t)received.at(4) == 0x49 && (uint8_t)received.at(5) == 0x04)
        {
            QByteArray response = received;
            response.remove(0, 7);
            
            emit LOG_I("CAL ID: " + response, true, true);
            if (cmd_type == "read")
                ecuCalDef->RomId.insert(0, QString(response) + "_");
        }
        else
        {
            emit LOG_E("Wrong response from ECU: " + FileActions::parse_nrc_message(received.mid(4, received.length()-1)), true, true);
            
        }
    }
    else
    {
        emit LOG_E("No valid response from ECU", true, true);
        
    }

    emit LOG_I("Requesting CVN", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x09);
    output.append((uint8_t)0x06);
    if (!send_info(output)) return STATUS_ERROR;
    
    delay(50);
    received = receive_info();
    if (received.length() > 5)
    {
        if ((uint8_t)received.at(4) == 0x49 && (uint8_t)received.at(5) == 0x06)
        {
            QByteArray response = received;
            response.remove(0, 7);
            QString msg;
            msg.clear();
            for (int i = 0; i < response.length(); i++)
                msg.append(QString("%1").arg((uint8_t)response.at(i),2,16,QLatin1Char('0')).toUpper());
            
            emit LOG_I("CVN: " + msg, true, true);
        }
        else
        {
            emit LOG_E("Wrong response from ECU: " + FileActions::parse_nrc_message(received.mid(4, received.length()-1)), true, true);
            
        }
    }
    else
    {
        emit LOG_E("No valid response from ECU", true, true);
        
    }

    emit LOG_I("Initializing bootloader...", true, true);

    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0xA8);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0xD7);

    
    if (!send_info(output)) return STATUS_ERROR;
    delay(200);
    received = receive_info();
    

    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0xA8);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x01);
    output.append((uint8_t)0x3B);

    
    if (!send_info(output)) return STATUS_ERROR;
    delay(200);
    received = receive_info();
    

    if (reading && kill_process) return STATUS_ERROR;
    emit LOG_I(reading ? "Identification complete; diagnostic access is not yet established." :
               "Test script complete", true, true);
    return STATUS_SUCCESS;
}

/*
 * Read memory from Subaru TCU Hitachi CAN bootloader
 *
 * @return success
 */
int FlashEcuSubaruHitachiSH72543rCan::identify_sh7059()
{
    sh7059_identity_confirmed = false;
    sh7059_cal_id.clear();
    QByteArray response, ecuId;
    if (read_exchange(QByteArray::fromHex("000007E00904"), response,
                      0x09, {0x49, 0x04, 0x01}, 23) &&
        rom_checksum_profile::validSh7059CalId(response.constData() + 7, 8))
        sh7059_cal_id = response.mid(7, 8);
    else
        emit LOG_W("SH7059 CAL ID not available or invalid.", true, true);

    if (!kill_process && read_exchange(QByteArray::fromHex("000007E0AA"), response,
                                       0xAA, {0xEA}) && response.size() >= 13)
    {
        const QByteArray id = response.mid(8, 5);
        if (id != QByteArray::fromHex("0000000000") && id != QByteArray::fromHex("FFFFFFFFFF"))
            ecuId = id;
    }
    if (ecuId.isEmpty())
        emit LOG_W("SH7059 ECU ID not available or invalid.", true, true);
    if (kill_process || (sh7059_cal_id.isEmpty() && ecuId.isEmpty()))
    {
        emit LOG_E("SH7059 identification failed: no valid identifier received or operation cancelled.", true, true);
        return STATUS_ERROR;
    }
    sh7059_identity_confirmed = true;
    if (cmd_type == "read")
    {
        if (!sh7059_cal_id.isEmpty() && !ecuId.isEmpty())
            ecuCalDef->RomId = QString::fromLatin1(sh7059_cal_id) + "_" + QString::fromLatin1(ecuId.toHex().toUpper()) + "_";
        else if (!sh7059_cal_id.isEmpty())
            ecuCalDef->RomId = QString::fromLatin1(sh7059_cal_id) + "_";
        else
            ecuCalDef->RomId = QString::fromLatin1(ecuId.toHex().toUpper()) + "_";
    }
    if (!sh7059_cal_id.isEmpty())
        emit LOG_I("CAL ID: " + QString::fromLatin1(sh7059_cal_id), true, true);
    if (!ecuId.isEmpty())
        emit LOG_I("ECU ID: " + QString::fromLatin1(ecuId.toHex().toUpper()), true, true);
    emit LOG_I("SH7059 identification received; physical flash size is not independently verified.", true, true);
    return STATUS_SUCCESS;
}

bool FlashEcuSubaruHitachiSH72543rCan::send_checked_frame(const QByteArray &request, bool cleanup)
{
    if ((!cleanup && kill_process) || !serial->is_serial_port_open())
        return false;
    bool ok;
    if (serial->isDirectConnection())
        ok = serial->write_serial_frame_checked(request);
    else {
        serial->write_serial_data_echo_check(request);
        ok = serial->is_serial_port_open();
    }
    if (!ok) emit LOG_E("Hitachi request was not accepted by the transport.", true, true);
    return ok;
}

bool FlashEcuSubaruHitachiSH72543rCan::read_exchange(
    const QByteArray &request, QByteArray &response, uint8_t service,
    std::initializer_list<uint8_t> positive, int exactSize, int settleMs, bool cleanup)
{
    using namespace HitachiSh7254rReply;
    if (!send_checked_frame(request, cleanup)) return false;
    if (settleMs) delay(settleMs);
    QElapsedTimer timer;
    timer.start();
    const auto result = wait(response, service, positive, exactSize,
        read_timeout_ms, read_pending_ms,
        [&](int ms) { return serial->read_serial_data(static_cast<uint16_t>(ms)); },
        [&] { return timer.elapsed(); },
        [&] { return !cleanup && kill_process; });
    if (result == Result::Positive) return true;
    const char *reason = result == Result::Cancelled ? "cancelled" :
                         result == Result::Timeout ? "timeout" :
                         result == Result::Negative ? "negative ECU response" : "invalid ECU response";
    emit LOG_E(QString("Hitachi diagnostic request 0x%1 failed: %2")
               .arg(service, 2, 16, QLatin1Char('0')).arg(reason), true, true);
    return false;
}

bool FlashEcuSubaruHitachiSH72543rCan::finish_read_session()
{
    QByteArray response;
    const bool ok = read_exchange(QByteArray::fromHex("000007E01001"), response,
                                  0x10, {0x50, 0x01}, 0, 0, true);
    if (!ok)
        emit LOG_W("Diagnostic session cleanup was not confirmed; check ECU state.", true, true);
    return ok;
}

int FlashEcuSubaruHitachiSH72543rCan::read_mem(uint32_t start_addr, uint32_t length)
{
    // This driver exposes complete selected-model reads, not arbitrary ranges.
    // Reject invalid geometry before sending any session request.
    const auto &device = flashdevices[mcu_type_index];
    const uint32_t pagesize = 0x400;
    if (kill_process || kernel_alive || start_addr != 0 || length != device.romsize ||
        (length != 0x180000 && length != 0x200000 && length != 0x280000) ||
        (length == 0x180000 && !sh7059_identity_confirmed) || length % pagesize)
    {
        emit LOG_E("Invalid or unavailable Hitachi ROM read geometry.", true, true);
        return STATUS_ERROR;
    }

    QByteArray image;
    const int status = read_image(length, image);
    read_cleanup_ok = finish_read_session();
    if (status != STATUS_SUCCESS || kill_process)
        return STATUS_ERROR;

    if (length == 0x180000 && !sh7059_cal_id.isEmpty() && image.mid(0x19040, 8) != sh7059_cal_id)
    {
        emit LOG_E("SH7059 readback calibration does not match the identified target.", true, true);
        return STATUS_ERROR;
    }
    ecuCalDef->FullRomData = image;
    emit LOG_I("Selected ROM range read completely.", true, true);
    return STATUS_SUCCESS;
}

int FlashEcuSubaruHitachiSH72543rCan::read_image(uint32_t length, QByteArray &image)
{
    const uint32_t pagesize = 0x400;
    QByteArray received;
    if (!read_exchange(QByteArray::fromHex("000007E01003"), received,
                       0x10, {0x50, 0x03}, 0, 200))
        return STATUS_ERROR;

    emit LOG_I("Starting seed request...", true, true);
    if (!read_exchange(QByteArray::fromHex("000007E02701"), received,
                       0x27, {0x67, 0x01}, 0, 200))
        return STATUS_ERROR;
    if (received.size() < 10)
    {
        emit LOG_E("Invalid Hitachi seed response length.", true, true);
        return STATUS_ERROR;
    }
    const QByteArray seed = received.mid(6, 4);
    const QByteArray seed_key = generate_can_seed_key(seed);
    QByteArray output = QByteArray::fromHex("000007E02702");
    output.append(seed_key);
    if (!read_exchange(output, received, 0x27, {0x67, 0x02}, 0, 200))
        return STATUS_ERROR;

    emit LOG_I("Reading selected ROM range; physical flash size is not independently verified.", true, true);
    output = QByteArray::fromHex("000007E02324000000000400");
    image.reserve(static_cast<int>(length));
    QElapsedTimer timer;
    timer.start();
    for (uint32_t addr = 0; addr < length; addr += pagesize)
    {
        if (kill_process) return STATUS_ERROR;
        output[7] = char((addr >> 16) & 0xFF);
        output[8] = char((addr >> 8) & 0xFF);
        output[9] = char(addr & 0xFF);
        if (!read_exchange(output, received, 0x23, {0x63}, 5 + pagesize))
        {
            emit LOG_E(QString("ROM read stopped at 0x%1; incomplete image discarded.").arg(addr, 0, 16), true, true);
            return STATUS_ERROR;
        }
        image.append(received.mid(5));
        const auto elapsed = timer.restart();
        const auto speed = elapsed > 0 ? (pagesize * 1000 / elapsed) : 0;
        const auto remaining = speed > 0 ? (length - addr - pagesize) / speed : 0;
        emit LOG_I(QString("Kernel read addr: 0x%1 length: 0x%2, %3 B/s, %4 s remain")
                   .arg(addr, 8, 16, QLatin1Char('0')).arg(pagesize, 0, 16).arg(speed).arg(remaining), true, true);
        set_progressbar_value(static_cast<int>(100ULL * (addr + pagesize) / length));
    }

    return !kill_process && static_cast<uint32_t>(image.size()) == length
        ? STATUS_SUCCESS : STATUS_ERROR;
}

/*
 * Write memory to Subaru Hitachi CAN 32bit ECUs, on board kernel
 *
 * @return success
 */

int FlashEcuSubaruHitachiSH72543rCan::write_mem()
{
    QByteArray filedata;
    QString file_name_str;
    QString filename;

    filedata = ecuCalDef->FullRomData;
    if (flashdevices[mcu_type_index].romsize == 0x180000)
    {
        if (!sh7059_identity_confirmed || kernel_alive ||
            !rom_checksum_profile::supportedSh7059Image(filedata.constData(), std::size_t(filedata.size())))
        {
            emit LOG_E("SH7059 image or target not admitted; nothing erased.", true, true);
            return STATUS_ERROR;
        }
        if (sh7059_cal_id.isEmpty())
            emit LOG_W("ECU CAL ID is unavailable; comparison with the loaded ROM was not possible.", true, true);
        else if (filedata.mid(0x19040, 8) != sh7059_cal_id)
        {
            if (require_sh7059_cal_id_match)
            {
                emit LOG_E("ECU CAL ID does not match the loaded ROM CAL ID. Write cancelled.", true, true);
                return STATUS_ERROR;
            }
            emit LOG_W("ECU CAL ID does not match the loaded ROM CAL ID.", true, true);
        }
    }

    // Refuse to start (before anything is erased) if the image does not cover every flashed block of the
    // memory model. Otherwise the transfer loop would read past the end of the image, e.g. a 2 MB file
    // opened against the 2.5 MB SH72544R model.
    uint32_t rom_end = 0;
    for (unsigned b = 0; b < flashdevices[mcu_type_index].numblocks; b++)
    {
        uint32_t end = flashdevices[mcu_type_index].fblocks[b].start + flashdevices[mcu_type_index].fblocks[b].len;
        if (end > rom_end)
            rom_end = end;
    }
    if ((uint32_t)filedata.length() < rom_end)
    {
        emit LOG_E("ROM image is " + QString::number(filedata.length()) + " bytes, memory model " + QString(flashdevices[mcu_type_index].name)
                   + " needs " + QString::number(rom_end) + " bytes. Nothing was erased.", true, true);
        return STATUS_ERROR;
    }
    // The image must be exactly the memory model's size: a 2.5 MB SH72544R image under the 2 MB SH72543R model would
    // otherwise have only its first 2 MB written.
    if ((uint32_t)filedata.length() != flashdevices[mcu_type_index].romsize)
    {
        emit LOG_E("ROM image is " + QString::number(filedata.length()) + " bytes, memory model " + QString(flashdevices[mcu_type_index].name)
                   + " is " + QString::number(flashdevices[mcu_type_index].romsize) + " bytes. Pick the protocol of this ROM's ECU. Nothing was erased.", true, true);
        return STATUS_ERROR;
    }

    QScopedArrayPointer<uint8_t> data_array(new uint8_t[filedata.length()]);

    int block_modified[16] = {0,1,1};   // assume blocks after 0x8000 are modified

    unsigned bcnt;  // 13 blocks in M32R_512kB, but kernelmemorymodels.h has 11. Of these 11, the first 3 are not flashed by OBK
    unsigned blockno;

    //encrypt the data
    filedata = encrypt_payload(filedata, filedata.length());
    if (static_cast<uint32_t>(filedata.length()) != flashdevices[mcu_type_index].romsize)
    {
        emit LOG_E("Payload transformation returned an unexpected length; nothing erased.", true, true);
        return STATUS_ERROR;
    }

    for (int i = 0; i < filedata.length(); i++)
    {
        data_array[i] = filedata.at(i);
    }

    bcnt = 0;
    emit LOG_I("Blocks to flash: ", true, false);
    for (blockno = 0; blockno < flashdevices[mcu_type_index].numblocks; blockno++) {
        if (block_modified[blockno]) {
            emit LOG_I(QString::number(blockno) + ", ", false, false);
            bcnt += 1;
        }
    }
    emit LOG_I(" (total: " + QString::number(bcnt) + ")", false, true);

    if (bcnt)
    {
        emit LOG_I("--- erasing ECU flash memory ---", true, true);
        if (erase_mem())
        {
            emit LOG_I("--- erasing did not complete successfully ---", true, true);
            return STATUS_ERROR;
        }

        flashbytescount = 0;
        flashbytesindex = 0;

        for (blockno = 0; blockno < flashdevices[mcu_type_index].numblocks; blockno++)
        {
            if (block_modified[blockno])
            {
                flashbytescount += flashdevices[mcu_type_index].fblocks[blockno].len;
            }
        }

        emit LOG_I("--- Start writing ROM file to ECU flash memory ---", true, true);
        for (blockno = 0; blockno < flashdevices[mcu_type_index].numblocks; blockno++)  // hack so that only 1 flash loop done for the entire ROM above 0x8000
        {
            if (block_modified[blockno])
            {
                if (reflash_block(&data_array[flashdevices[mcu_type_index].fblocks->start], &flashdevices[mcu_type_index], blockno))
                {
                    emit LOG_I("Block " + QString::number(blockno) + " reflash failed.", true, true);
                    return STATUS_ERROR;
                }
                else
                {
                    flashbytesindex += flashdevices[mcu_type_index].fblocks[blockno].len;
                    emit LOG_I("Block " + QString::number(blockno) + " reflash complete.", true, true);
                }
            }
        }

    }
    else
    {
        emit LOG_E("No blocks programmed; ECU checksum verification was not performed.", true, true);
        return STATUS_ERROR;
    }

    return STATUS_SUCCESS;

}

/*
 * Upload kernel to Subaru Denso CAN (iso15765) 32bit ECUs
 *
 * @return success
 */
int FlashEcuSubaruHitachiSH72543rCan::reflash_block(const uint8_t *newdata, const struct flashdev_t *fdt, unsigned blockno)
{
    if (!fdt || !newdata || blockno >= fdt->numblocks)
        return STATUS_ERROR;
    uint32_t start_address;
    uint32_t pl_len;
    uint16_t maxblocks;
    uint16_t blockctr;
    uint32_t blockaddr;

    uint32_t start = fdt->fblocks[blockno].start;
    uint16_t blocksize = 0x100;
    unsigned long chrono;
    unsigned curspeed = 0, tleft = 0;
    QElapsedTimer timer;

    QByteArray output;
    QByteArray received;
    QByteArray msg;

    set_progressbar_value(0);

    start_address = fdt->fblocks[blockno].start;
    pl_len = fdt->fblocks[blockno].len;
    if (!pl_len || pl_len % blocksize || pl_len / blocksize > 0xFFFF)
        return STATUS_ERROR;
    maxblocks = pl_len / blocksize;

    QString start_addr = QString("%1").arg((uint32_t)start_address,8,16,QLatin1Char('0')).toUpper();
    QString length = QString("%1").arg((uint32_t)pl_len,8,16,QLatin1Char('0')).toUpper();
    msg = QString("Flash block addr: 0x" + start_addr + " len: 0x" + length).toUtf8();
    emit LOG_I(msg, true, true);

    // Conservative pacing derived from the observed inter-page interval.
    // Do not inject a keep-alive or any other diagnostic request here.
    constexpr int pageSettleMs = 7;
    emit LOG_I(QString("Hitachi write: minimum %1 ms settling after each confirmed page.")
               .arg(pageSettleMs), true, true);
    timer.start();
    for (blockctr = 0; blockctr < maxblocks; blockctr++)
    {
        if (kill_process)
            return STATUS_ERROR;

        blockaddr = start_address + blockctr * blocksize;
        output.clear();
        output.append((uint8_t)0x00);
        output.append((uint8_t)0x00);
        output.append((uint8_t)0x07);
        output.append((uint8_t)0xE0);
        output.append((uint8_t)0xB6);
        output.append((uint8_t)(blockaddr >> 16) & 0xFF);
        output.append((uint8_t)(blockaddr >> 8) & 0xFF);
        output.append((uint8_t)blockaddr & 0xFF);
        
        for (int i = 0; i < blocksize; i++)
        {
            output.append((uint8_t)(newdata[i + blockaddr] & 0xFF));
        }
        // Every page is acknowledged or sent again; three failed tries in a row stop the write (page_write_retry.h).
        {
            PageWriteRetry::Options o;
            o.sid = 0xB6;
            // SH7059 retransmission safety is not established by the captures.
            // Stop on an uncertain acknowledgement instead of replaying a page.
            if (fdt->romsize == 0x180000) o.attempts = 1;
            o.address = blockaddr;
            o.answer_ms = serial_read_timeout;
            o.unit = "ECU";
            bool sendFailed = false;
            o.sendFailed = [&] { return sendFailed; };
            o.ignore = [](const QByteArray &frame) {
                return HitachiSh7254rReply::classify(frame, 0xB6, {0xF6}) == HitachiSh7254rReply::Result::Foreign;
            };
            QString error = PageWriteRetry::write_page(
                [&]() { sendFailed = !send_checked_frame(output); if (!sendFailed) delay(10); },
                [&](int ms) { return serial->read_serial_data(ms); },
                o, [&](const QString &line) { emit LOG_W(line, true, true); });
            if (!error.isEmpty())
            {
                emit LOG_E(error, true, true);
                return STATUS_ERROR;
            }
        }
        
        // The helper returned only after a positive page acknowledgement.
        // Also settle after the last page, before transfer completion.
        delay(pageSettleMs);

        QString start_address = QString("%1").arg(start,8,16,QLatin1Char('0'));
        QString block_len = QString("%1").arg(blocksize,8,16,QLatin1Char('0')).toUpper();
        msg = QString("Kernel write addr: 0x%1 length: 0x%2, %3 B/s %4 s remain").arg(start_address).arg(block_len).arg(curspeed, 6, 10, QLatin1Char(' ')).arg(tleft, 6, 10, QLatin1Char(' ')).toUtf8();
        emit LOG_I(msg, true, true);

        start += blocksize;

        chrono = timer.elapsed();
        timer.start();

        if (!chrono) {
            chrono += 1;
        }
        curspeed = blocksize * (1000.0f / chrono);  //avg B/s
        if (!curspeed) {
            curspeed += 1;
        }

        const uint64_t done = uint64_t(flashbytesindex) + uint64_t(blockctr + 1) * blocksize;
        tleft = done < flashbytescount ? (flashbytescount - done) / curspeed : 0;
        if (tleft > 9999) {
            tleft = 9999;
        }
        tleft++;

        float pleft = (float)blockctr / (float)maxblocks * 100;
        set_progressbar_value(pleft);

    }

    emit LOG_I("Closing out Flashing of this block...", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x37);

    if (programming_exchange(output, received, 0x37, {0x77}, 16000) != HitachiSh7254rReply::Result::Positive)
    {
        emit LOG_E("Transfer completion not confirmed; ECU state may be uncertain.", true, true);
        return STATUS_ERROR;
    }
    emit LOG_I("Flashing of block closed", true, true);

    delay(100);

    emit LOG_I("Verifying checksum...", true, true);
    output.clear();
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x31);
    output.append((uint8_t)0x01);
    output.append((uint8_t)0x02);
    output.append((uint8_t)0x02);
    output.append((uint8_t)0x01);

    if (programming_exchange(output, received, 0x31, {0x71, 0x01, 0x02, 0x02}, 60000) != HitachiSh7254rReply::Result::Positive)
    {
        emit LOG_E("ECU checksum confirmation failed; image match is not established.", true, true);
        return STATUS_ERROR;
    }
    emit LOG_I("ECU checksum confirmed (not a byte-for-byte image verification).", true, true);
    set_progressbar_value(100);
    return STATUS_SUCCESS;
}

/*
 * Erase Subaru Hitachi ECU CAN (iso15765)
 *
 * @return success
 */
/*
 * The RequestDownload message (header included). The download window is the flashed block of the selected memory model:
 * 0x006000 / 0x1FA000 for SH72543R (2 MB) and 0x006000 / 0x27A000 for SH72544R (2.5 MB). Address and length are sent as
 * 3 bytes each (format 0x33). `length_override` (non-zero) asks for another length, for the flash size check in erase_mem.
 *
 * @return the message, empty when the memory model has no usable flash block
 */
QByteArray FlashEcuSubaruHitachiSH72543rCan::request_download_message(uint32_t length_override)
{
    QByteArray output;

    if (flashdevices[mcu_type_index].numblocks < 2)
    {
        emit LOG_E("Memory model has no flash block to write", true, true);
        return output;
    }
    uint32_t dl_start = flashdevices[mcu_type_index].fblocks[1].start;
    uint32_t dl_len = length_override ? length_override : flashdevices[mcu_type_index].fblocks[1].len;
    if (dl_start > 0xFFFFFF || dl_len > 0xFFFFFF)
    {
        emit LOG_E("Download window does not fit 3-byte address/length", true, true);
        return output;
    }

    output.append((uint8_t)0x00);
    output.append((uint8_t)0x00);
    output.append((uint8_t)0x07);
    output.append((uint8_t)0xE0);
    output.append((uint8_t)0x34);
    output.append((uint8_t)0x04);
    output.append((uint8_t)0x33);
    output.append((uint8_t)((dl_start >> 16) & 0xFF));
    output.append((uint8_t)((dl_start >> 8) & 0xFF));
    output.append((uint8_t)(dl_start & 0xFF));
    output.append((uint8_t)((dl_len >> 16) & 0xFF));
    output.append((uint8_t)((dl_len >> 8) & 0xFF));
    output.append((uint8_t)(dl_len & 0xFF));
    return output;
}

HitachiSh7254rReply::Result FlashEcuSubaruHitachiSH72543rCan::programming_exchange(
    const QByteArray &request, QByteArray &response, uint8_t service,
    std::initializer_list<uint8_t> positive, int completionMs, int settleMs)
{
    using namespace HitachiSh7254rReply;
    response.clear();
    if (request.isEmpty() || !send_checked_frame(request))
        return Result::TransportError;
    if (settleMs) delay(settleMs);
    QElapsedTimer timer;
    timer.start();
    const auto read = [&](int ms) { return serial->read_serial_data(static_cast<uint16_t>(ms)); };
    const auto elapsed = [&] { return timer.elapsed(); };
    if (completionMs > 0)
        return waitCompletion(response, service, positive, completionMs, serial_read_timeout, read, elapsed);
    return wait(response, service, positive, 0, serial_read_timeout, 5000,
                read, elapsed, [&] { return kill_process; });
}

int FlashEcuSubaruHitachiSH72543rCan::erase_mem()
{
    using HitachiSh7254rReply::Result;
    QByteArray output;
    QByteArray received;
    if (kill_process || !serial->is_serial_port_open())
        return STATUS_ERROR;

    if (flashdevices[mcu_type_index].romsize == 0x180000 &&
        (!sh7059_identity_confirmed || kernel_alive))
    {
        emit LOG_E("SH7059 requires identified normal access; nothing erased.", true, true);
        return STATUS_ERROR;
    }

    // Preserve the existing normal programming access sequence. Every required
    // step must succeed before erase is allowed.
    if (!kernel_alive)
    {
        if (programming_exchange(QByteArray::fromHex("000007E01043"), received,
                                 0x10, {0x50, 0x43}, 0, 200) != Result::Positive)
        {
            emit LOG_E("Programming session was not confirmed; nothing erased.", true, true);
            return STATUS_ERROR;
        }

        if (programming_exchange(QByteArray::fromHex("000007E02701"), received,
                                 0x27, {0x67, 0x01}, 0, 200) != Result::Positive ||
            received.size() < 10)
        {
            emit LOG_E("Programming access response invalid; nothing erased.", true, true);
            return STATUS_ERROR;
        }
        const QByteArray seed_key = generate_can_seed_key(received.mid(6, 4));
        output = QByteArray::fromHex("000007E02702");
        output.append(seed_key);
        if (programming_exchange(output, received, 0x27, {0x67, 0x02}, 0, 200) != Result::Positive)
        {
            emit LOG_E("Programming access not confirmed; nothing erased.", true, true);
            return STATUS_ERROR;
        }
        if (programming_exchange(QByteArray::fromHex("000007E01042"), received,
                                 0x10, {0x50, 0x42}, 0, 200) != Result::Positive)
        {
            emit LOG_E("Programming kernel not confirmed; nothing erased.", true, true);
            return STATUS_ERROR;
        }
    }

    // Existing download-window check. Pending, malformed and absent responses
    // are not evidence of a smaller ECU. A negative response is only a window
    // rejection, not independent proof of physical ECU identity.
    if (flashdevices[mcu_type_index].romsize == 0x200000)
    {
        const auto probe = programming_exchange(request_download_message(0x27A000), received,
                                                 0x34, {0x74, 0x20, 0x01, 0x04}, 0, 200);
        if (probe == Result::Positive)
        {
            emit LOG_E("ECU accepts the larger flash window; selected 2 MiB protocol is incompatible. Nothing erased.", true, true);
            return STATUS_ERROR;
        }
        if (probe != Result::Negative)
        {
            emit LOG_E("Flash window compatibility check inconclusive; nothing erased.", true, true);
            return STATUS_ERROR;
        }
        emit LOG_W("Larger flash window rejected; exact physical ECU identity is not independently verified.", true, true);
    }

    output = request_download_message();
    if (programming_exchange(output, received, 0x34, {0x74, 0x20, 0x01, 0x04}, 0, 200) != Result::Positive)
    {
        emit LOG_E("Selected download window not confirmed; nothing erased.", true, true);
        return STATUS_ERROR;
    }

    // Do not discard the first response or retransmit an uncertain erase.
    // Wait for the complete routine identifier under one bounded deadline.
    emit LOG_I("Erasing ECU ROM...", true, true);
    delay(100);
    if (programming_exchange(QByteArray::fromHex("000007E0310102010FFFFFFF"), received,
                             0x31, {0x71, 0x01, 0x02, 0x01}, 50000) != Result::Positive)
    {
        emit LOG_E("Flash erase completion not confirmed; ECU state may be uncertain. Write stopped.", true, true);
        return STATUS_ERROR;
    }

    emit LOG_I("Flash erased! Starting flash write, do not power off!", true, true);
    return STATUS_SUCCESS;
}


/*
 * Generate tcu hitachi can seed key from received seed bytes
 *
 * @return seed key (4 bytes)
 */
QByteArray FlashEcuSubaruHitachiSH72543rCan::generate_can_seed_key(QByteArray requested_seed)
{
    QByteArray key;

    const uint16_t keytogenerateindex[]={
//1
//        0x78B1, 0x4625, 0x201C, 0x9EA5,
//        0xAD6B, 0x35F4, 0xFD21, 0x5E71,
//        0xB046, 0x7F4A, 0x4B75, 0x93F9,
//        0x1895, 0x8961, 0x3ECC, 0x862B
//Normal2
        0x794B, 0x3CAF, 0x3019, 0x8B57,
        0x52A0, 0xA77C, 0x38C9, 0xB0B5,
        0x6520, 0x3B66, 0xA09D, 0x2877,
        0x479F, 0xB685, 0x7568, 0x84D7
    };

    const uint8_t indextransformation[]={
        0x5, 0x6, 0x7, 0x1, 0x9, 0xC, 0xD, 0x8,
        0xA, 0xD, 0x2, 0xB, 0xF, 0x4, 0x0, 0x3,
        0xB, 0x4, 0x6, 0x0, 0xF, 0x2, 0xD, 0x9,
        0x5, 0xC, 0x1, 0xA, 0x3, 0xD, 0xE, 0x8
    };

    key = calculate_seed_key(requested_seed, keytogenerateindex, indextransformation);

    return key;
}

/*
 * Calculate subaru tcu hitachi seed key from received seed bytes
 *
 * @return seed key (4 bytes)
 */
QByteArray FlashEcuSubaruHitachiSH72543rCan::calculate_seed_key(QByteArray requested_seed, const uint16_t *keytogenerateindex, const uint8_t *indextransformation)
{
    QByteArray key;

    uint32_t seed, index;
    uint16_t wordtogenerateindex, wordtobeencrypted, encryptionkey;
    int ki, n;

    seed = (requested_seed.at(0) << 24) & 0xFF000000;
    seed += (requested_seed.at(1) << 16) & 0x00FF0000;
    seed += (requested_seed.at(2) << 8) & 0x0000FF00;
    seed += requested_seed.at(3) & 0x000000FF;
    //seed = reconst_32(seed8);

    for (ki = 15; ki >= 0; ki--) {

        wordtogenerateindex = seed;
        wordtobeencrypted = seed >> 16;
        index = wordtogenerateindex ^ keytogenerateindex[ki];
        index += index << 16;
        encryptionkey = 0;

        for (n = 0; n < 4; n++) {
            encryptionkey += indextransformation[(index >> (n * 4)) & 0x1F] << (n * 4);
        }

        encryptionkey = (encryptionkey >> 3) + (encryptionkey << 13);
        seed = (encryptionkey ^ wordtobeencrypted) + (wordtogenerateindex << 16);
    }

    seed = (seed >> 16) + (seed << 16);

    key.clear();
    key.append((uint8_t)(seed >> 24));
    key.append((uint8_t)(seed >> 16));
    key.append((uint8_t)(seed >> 8));
    key.append((uint8_t)seed);

    //write_32b(seed, key);

    return key;
}
/*
 * Encrypt upload data
 *
 * @return encrypted data
 */

QByteArray FlashEcuSubaruHitachiSH72543rCan::encrypt_payload(QByteArray buf, uint32_t len)
{
    QByteArray encrypted;

    const uint16_t keytogenerateindex[]={
//	0x5FB1, 0xA7CA, 0x42DA, 0xB740
       0xB740, 0x42DA, 0xA7CA, 0x5FB1
    };

    const uint8_t indextransformation[]={
        0x5, 0x6, 0x7, 0x1, 0x9, 0xC, 0xD, 0x8,
        0xA, 0xD, 0x2, 0xB, 0xF, 0x4, 0x0, 0x3,
        0xB, 0x4, 0x6, 0x0, 0xF, 0x2, 0xD, 0x9,
        0x5, 0xC, 0x1, 0xA, 0x3, 0xD, 0xE, 0x8
    };

    encrypted = calculate_payload(buf, len, keytogenerateindex, indextransformation);

    return encrypted;
}

QByteArray FlashEcuSubaruHitachiSH72543rCan::decrypt_payload(QByteArray buf, uint32_t len)
{
    QByteArray decrypt;

    const uint16_t keytogenerateindex[]={
//	0xB740, 0x42DA, 0xA7CA, 0x5FB1
	0x5FB1, 0xA7CA, 0x42DA, 0xB740
    };

    const uint8_t indextransformation[]={
        0x5, 0x6, 0x7, 0x1, 0x9, 0xC, 0xD, 0x8,
        0xA, 0xD, 0x2, 0xB, 0xF, 0x4, 0x0, 0x3,
        0xB, 0x4, 0x6, 0x0, 0xF, 0x2, 0xD, 0x9,
        0x5, 0xC, 0x1, 0xA, 0x3, 0xD, 0xE, 0x8
    };

    decrypt = calculate_payload(buf, len, keytogenerateindex, indextransformation);

    return decrypt;
}

QByteArray FlashEcuSubaruHitachiSH72543rCan::calculate_payload(QByteArray buf, uint32_t len, const uint16_t *keytogenerateindex, const uint8_t *indextransformation)
{
    QByteArray encrypted;
    uint32_t datatoencrypt32, index;
    uint16_t wordtogenerateindex, wordtobeencrypted, encryptionkey;
    int ki, n;

    if (!buf.length() || !len) {
        return NULL;
    }

    encrypted.clear();

    len &= ~3;
    for (uint32_t i = 0; i < len; i += 4) {
        datatoencrypt32 = ((buf.at(i) << 24) & 0xFF000000) | ((buf.at(i + 1) << 16) & 0xFF0000) | ((buf.at(i + 2) << 8) & 0xFF00) | (buf.at(i + 3) & 0xFF);

        for (ki = 0; ki < 4; ki++) {

            wordtogenerateindex = datatoencrypt32;
            wordtobeencrypted = datatoencrypt32 >> 16;
            index = wordtogenerateindex ^ keytogenerateindex[ki];
            index += index << 16;
            encryptionkey = 0;

            for (n = 0; n < 4; n++) {
                encryptionkey += indextransformation[(index >> (n * 4)) & 0x1F] << (n * 4);
            }

            encryptionkey = (encryptionkey >> 3) + (encryptionkey << 13);
            datatoencrypt32 = (encryptionkey ^ wordtobeencrypted) + (wordtogenerateindex << 16);
        }

        datatoencrypt32 = (datatoencrypt32 >> 16) + (datatoencrypt32 << 16);

        encrypted.append((datatoencrypt32 >> 24) & 0xFF);
        encrypted.append((datatoencrypt32 >> 16) & 0xFF);
        encrypted.append((datatoencrypt32 >> 8) & 0xFF);
        encrypted.append(datatoencrypt32 & 0xFF);
        //encrypted.append(sub_encrypt(tempbuf));
    }
    return encrypted;
}

/*
 * Parse QByteArray to readable form
 *
 * @return parsed message
 */
QString FlashEcuSubaruHitachiSH72543rCan::parse_message_to_hex(QByteArray received)
{
    QString msg;

    for (int i = 0; i < received.length(); i++)
    {
        msg.append(QString("%1 ").arg((uint8_t)received.at(i),2,16,QLatin1Char('0')).toUtf8());
    }

    return msg;
}

void FlashEcuSubaruHitachiSH72543rCan::set_progressbar_value(int value)
{
    if (ui->progressbar)
        ui->progressbar->setValue(value);
    QCoreApplication::processEvents(QEventLoop::AllEvents, 100);
}

void FlashEcuSubaruHitachiSH72543rCan::delay(int timeout)
{
    QElapsedTimer timer;
    timer.start();
    while (timer.elapsed() < timeout)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 1);
}

