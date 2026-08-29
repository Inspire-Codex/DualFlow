import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ScrollView {
    id: root
    objectName: "rulesPage"
    required property var theme
    clip: true
    contentWidth: availableWidth
    contentHeight: rulesContent.implicitHeight
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    Connections {
        target: bridge
        function onPageIndexChanged() {
            if (bridge.pageIndex === 2 && root.contentItem)
                root.contentItem.contentY = 0
        }
    }

    ColumnLayout {
        id: rulesContent
        width: root.availableWidth
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 2
                Label { text: "规则"; color: root.theme.foreground; font.pixelSize: root.theme.titleSize; font.weight: Font.DemiBold }
                Label { text: "只让明确启用的程序、目录与域名进入校园网白名单"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                theme: root.theme
                text: bridge.busy ? "检测中" : "检测运行态"
                iconName: "refresh.svg"
                compact: true
                enabled: !bridge.busy
                onClicked: bridge.refresh()
            }
            ActionButton { theme: root.theme; text: bridge.busy ? "应用中" : "应用规则"; kind: "primary"; enabled: !bridge.busy; onClicked: bridge.applyRules() }
        }

        Rectangle {
            visible: bridge.pendingReload
            Layout.fillWidth: true
            Layout.preferredHeight: 58
            radius: 10
            color: root.theme.fallbackSoft
            border.width: 1
            border.color: root.theme.fallback
            Accessible.role: Accessible.AlertMessage
            Accessible.name: "覆写已写入，等待手动重载 Biuuu"

            RowLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 10
                Image { source: bridge.assetUrl("alert.svg"); sourceSize.width: 20; sourceSize.height: 20 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label { text: "等待手动重载"; color: root.theme.fallback; font.pixelSize: root.theme.bodySize; font.weight: Font.DemiBold }
                    Label { text: "DualFlow 不会自动重启 Biuuu、切换 TUN 或代理模式。"; color: root.theme.foreground; font.pixelSize: root.theme.metaSize }
                }
                ActionButton {
                    theme: root.theme
                    text: bridge.busy ? "检测中" : "检查是否已加载"
                    iconName: "refresh.svg"
                    compact: true
                    enabled: !bridge.busy
                    onClicked: bridge.refresh()
                }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: customContent.implicitHeight + 32
            theme: root.theme

            ColumnLayout {
                id: customContent
                anchors.fill: parent
                spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "自定义白名单"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                    StatusPill { theme: root.theme; text: "最终兜底 MATCH,Biuuu"; iconName: "check.svg"; tone: root.theme.hotspot; fill: root.theme.hotspotSoft }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TextField {
                        id: domainField
                        Layout.fillWidth: true
                        implicitHeight: root.theme.controlHeight
                        placeholderText: "输入域名，例如 example.com"
                        color: root.theme.foreground
                        placeholderTextColor: root.theme.muted
                        selectByMouse: true
                        Accessible.name: "校园白名单域名"
                        background: Rectangle {
                            radius: 8
                            color: root.theme.surfaceElevated
                            border.width: domainField.activeFocus ? 2 : 1
                            border.color: domainField.activeFocus ? root.theme.focusRing : root.theme.border
                        }
                        onAccepted: {
                            bridge.addDomain(text)
                            text = ""
                        }
                    }
                    ActionButton {
                        theme: root.theme
                        text: "添加域名"
                        iconName: "plus.svg"
                        compact: true
                        onClicked: {
                            bridge.addDomain(domainField.text)
                            domainField.text = ""
                        }
                    }
                    ActionButton { theme: root.theme; text: "添加程序…"; iconName: "file.svg"; compact: true; onClicked: bridge.chooseExecutable() }
                    ActionButton { theme: root.theme; text: "添加目录…"; iconName: "folder.svg"; compact: true; onClicked: bridge.chooseDirectory() }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Repeater {
                        id: customRuleRepeater
                        model: bridge.customRuleModel
                        delegate: Rectangle {
                            required property string kind
                            required property string value
                            required property string display
                            required property int index
                            Layout.fillWidth: true
                            Layout.preferredHeight: 36
                            radius: 7
                            color: root.theme.surfaceElevated
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 6
                                spacing: 8
                                Label { text: display; color: root.theme.primary; font.pixelSize: root.theme.metaSize; Layout.preferredWidth: 38 }
                                Label { Layout.fillWidth: true; text: value; color: root.theme.foreground; font.pixelSize: root.theme.metaSize; elide: Text.ElideMiddle }
                                ActionButton {
                                    theme: root.theme
                                    text: "删除"
                                    iconName: "trash.svg"
                                    kind: "danger"
                                    compact: true
                                    Accessible.name: "删除规则 " + value
                                    onClicked: bridge.removeCustomRule(index)
                                }
                            }
                        }
                    }
                }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: presetContent.implicitHeight + 32
            theme: root.theme

            ColumnLayout {
                id: presetContent
                anchors.fill: parent
                spacing: 0

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 42
                    Label { Layout.fillWidth: true; text: "检测到的预设"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                    Label { text: "逐项确认；关闭即不生成对应规则"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: root.theme.border }

                Repeater {
                    id: presetRepeater
                    model: bridge.presetModel
                    delegate: Rectangle {
                        required property string key
                        required property string name
                        required property string description
                        required property string category
                        required property bool active
                        required property bool detected
                        required property string scope
                        Layout.fillWidth: true
                        Layout.preferredHeight: 45
                        color: "transparent"

                        RowLayout {
                            anchors.fill: parent
                            spacing: 10
                            Switch {
                                id: presetSwitch
                                Layout.preferredWidth: 48
                                checked: active
                                focusPolicy: Qt.StrongFocus
                                Accessible.name: name + "校园白名单"
                                onToggled: bridge.setPresetEnabled(key, checked)
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                RowLayout {
                                    Layout.fillWidth: true
                                    Label { text: name; color: root.theme.foreground; font.pixelSize: root.theme.bodySize; font.weight: Font.Medium }
                                    Label { text: category; color: root.theme.muted; font.pixelSize: 11 }
                                    Item { Layout.fillWidth: true }
                                }
                                Label { Layout.fillWidth: true; text: description; color: root.theme.muted; font.pixelSize: 11; elide: Text.ElideRight }
                            }
                            Label { Layout.preferredWidth: 128; text: scope; color: root.theme.muted; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight; elide: Text.ElideMiddle }
                            StatusPill {
                                Layout.preferredWidth: 78
                                theme: root.theme
                                text: detected ? "已检测" : "待检测"
                                iconName: detected ? "check.svg" : "alert.svg"
                                tone: detected ? root.theme.campus : root.theme.muted
                                fill: detected ? root.theme.campusSoft : root.theme.surfaceElevated
                            }
                        }
                    }
                }
            }
        }

        Item { Layout.fillWidth: true; Layout.preferredHeight: 8 }
    }
}
