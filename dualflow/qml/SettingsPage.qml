import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ScrollView {
    id: root
    objectName: "settingsPage"
    required property var theme
    clip: true
    contentWidth: availableWidth
    contentHeight: settingsContent.implicitHeight
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    Connections {
        target: bridge
        function onPageIndexChanged() {
            if (bridge.pageIndex === 4 && root.contentItem)
                root.contentItem.contentY = 0
        }
    }

    component LabeledField: ColumnLayout {
        property alias label: fieldLabel.text
        property alias text: field.text
        property bool readOnly: true
        spacing: 5
        Label { id: fieldLabel; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
        TextField {
            id: field
            Layout.fillWidth: true
            implicitHeight: root.theme.controlHeight
            readOnly: parent.readOnly
            selectByMouse: true
            color: root.theme.foreground
            font.pixelSize: root.theme.metaSize
            background: Rectangle {
                radius: 8
                color: root.theme.surfaceElevated
                border.width: field.activeFocus ? 2 : 1
                border.color: field.activeFocus ? root.theme.focusRing : root.theme.border
            }
        }
    }

    ColumnLayout {
        id: settingsContent
        width: root.availableWidth
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 2
                Label { text: "设置"; color: root.theme.foreground; font.pixelSize: root.theme.titleSize; font.weight: Font.DemiBold }
                Label { text: "配置路径、提醒阈值、自启与本地账本；不会在此修改代理出口绑定"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
            }
            Item { Layout.fillWidth: true }
            ActionButton { Layout.alignment: Qt.AlignTop | Qt.AlignRight; theme: root.theme; text: "保存设置"; kind: "primary"; onClicked: bridge.saveSettings() }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 12

            Panel {
                Layout.fillWidth: true
                Layout.preferredHeight: 260
                theme: root.theme
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 12
                    Label { text: "网络与 Biuuu"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                    LabeledField { Layout.fillWidth: true; label: "校园接口 GUID"; text: bridge.campusInterfaceGuid }
                    LabeledField { Layout.fillWidth: true; label: "Biuuu 可执行文件"; text: bridge.biuuuExecutable }
                    LabeledField { Layout.fillWidth: true; label: "控制命名管道"; text: bridge.controllerPipe }
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.preferredHeight: 260
                theme: root.theme
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 12
                    Label { text: "外观与启动"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                    Label { text: "主题"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                    ComboBox {
                        id: themeCombo
                        Layout.fillWidth: true
                        implicitHeight: root.theme.controlHeight
                        model: ["跟随系统", "深色", "浅色"]
                        currentIndex: bridge.themeMode === "dark" ? 1 : bridge.themeMode === "light" ? 2 : 0
                        Accessible.name: "界面主题"
                        onActivated: bridge.setThemeMode(currentIndex === 1 ? "dark" : currentIndex === 2 ? "light" : "system")
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Label { text: "登录后自动启动托盘"; color: root.theme.foreground; font.pixelSize: root.theme.bodySize; font.weight: Font.Medium }
                            Label { text: "普通用户权限，不创建最高权限常驻任务"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                        }
                        Switch { checked: bridge.autostart; focusPolicy: Qt.StrongFocus; Accessible.name: "登录后自动启动 DualFlow"; onToggled: bridge.setAutostart(checked) }
                    }
                    StatusPill { theme: root.theme; text: root.theme.dark ? "当前：深色" : "当前：浅色"; iconName: "settings.svg"; tone: root.theme.primary; fill: root.theme.primarySoft }
                }
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 12

            Panel {
                Layout.fillWidth: true
                Layout.preferredHeight: 214
                theme: root.theme
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10
                    Label { text: "高耗提醒阈值"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: "持续速率（MB/s）"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
                        SpinBox { from: 1; to: 100; value: bridge.rateThresholdMib; editable: true; Accessible.name: "持续速率阈值"; onValueModified: bridge.setRateThresholdMib(value) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: "持续时间（秒）"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
                        SpinBox { from: 10; to: 600; stepSize: 10; value: bridge.rateDurationSeconds; editable: true; Accessible.name: "持续时间阈值"; onValueModified: bridge.setRateDurationSeconds(value) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: "日累计（MB）"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
                        SpinBox { from: 50; to: 10240; stepSize: 50; value: bridge.dailyThresholdMib; editable: true; Accessible.name: "日累计流量阈值"; onValueModified: bridge.setDailyThresholdMib(value) }
                    }
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.preferredHeight: 214
                theme: root.theme
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: "本地账本"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                        StatusPill { theme: root.theme; text: bridge.ledgerSize; iconName: "database.svg"; tone: root.theme.primary; fill: root.theme.primarySoft }
                    }
                    Label { Layout.fillWidth: true; text: "会话 7 天 · 分钟 30 天 · 小时 1 年 · 每日永久"; color: root.theme.muted; font.pixelSize: root.theme.bodySize; wrapMode: Text.Wrap }
                    Label { Layout.fillWidth: true; text: bridge.biuuuDataRoot; color: root.theme.muted; font.pixelSize: root.theme.metaSize; elide: Text.ElideMiddle }
                    Item { Layout.fillHeight: true }
                    RowLayout {
                        Layout.fillWidth: true
                        ActionButton { theme: root.theme; text: "导出 CSV"; compact: true; onClicked: bridge.exportCsv() }
                        ActionButton { theme: root.theme; text: "清空账本…"; kind: "danger"; compact: true; onClicked: bridge.openClearLedgerDialog() }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: 130
            theme: root.theme
            ColumnLayout {
                anchors.fill: parent
                spacing: 7
                Label { text: "诊断信息"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.preferredWidth: 150; text: "geosite.dat 哈希"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                    Label { Layout.fillWidth: true; text: bridge.geositeHash; color: root.theme.foreground; font.pixelSize: root.theme.metaSize; elide: Text.ElideMiddle }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.preferredWidth: 150; text: "修改时间"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                    Label { Layout.fillWidth: true; text: bridge.geositeModified; color: root.theme.foreground; font.pixelSize: root.theme.metaSize }
                }
            }
        }

        Item { Layout.fillWidth: true; Layout.preferredHeight: 8 }
    }
}
