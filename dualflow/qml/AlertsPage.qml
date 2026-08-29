import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ScrollView {
    id: root
    objectName: "alertsPage"
    required property var theme
    property string viewMode: "pending"
    clip: true
    contentWidth: availableWidth
    contentHeight: alertsContent.implicitHeight
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    Connections {
        target: bridge
        function onPageIndexChanged() {
            if (bridge.pageIndex === 3 && root.contentItem)
                root.contentItem.contentY = 0
        }
    }

    ColumnLayout {
        id: alertsContent
        width: root.availableWidth
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 2
                Label { text: "提醒"; color: root.theme.foreground; font.pixelSize: root.theme.titleSize; font.weight: Font.DemiBold }
                Label { text: "只提示仍走手机热点且未在白名单中的高耗流量；确认后才生成规则"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
            }
            Item { Layout.fillWidth: true }
            StatusPill {
                Layout.alignment: Qt.AlignTop | Qt.AlignRight
                theme: root.theme
                text: bridge.alertCount + " 项待处理"
                iconName: bridge.alertCount > 0 ? "alert.svg" : "check.svg"
                tone: bridge.alertCount > 0 ? root.theme.fallback : root.theme.campus
                fill: bridge.alertCount > 0 ? root.theme.fallbackSoft : root.theme.campusSoft
            }
        }

        Rectangle {
            visible: bridge.demoMode
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            radius: 9
            color: root.theme.primarySoft
            border.width: 1
            border.color: root.theme.primary
            RowLayout {
                anchors.fill: parent
                anchors.margins: 10
                Image { source: bridge.assetUrl("alert.svg"); sourceSize.width: 18; sourceSize.height: 18 }
                Label { Layout.fillWidth: true; text: "以下为受控演示候选与历史，不是本机真实流量。"; color: root.theme.foreground; font.pixelSize: root.theme.metaSize }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ActionButton {
                theme: root.theme
                text: "待处理 " + bridge.alertCount
                kind: root.viewMode === "pending" ? "primary" : "secondary"
                compact: true
                onClicked: root.viewMode = "pending"
            }
            ActionButton {
                theme: root.theme
                text: "处理历史 " + bridge.alertHistoryCount
                iconName: "history.svg"
                kind: root.viewMode === "history" ? "primary" : "secondary"
                compact: true
                onClicked: root.viewMode = "history"
            }
            Item { Layout.fillWidth: true }
        }

        ColumnLayout {
            visible: root.viewMode === "pending" && bridge.alertCount > 0
            Layout.fillWidth: true
            spacing: 10

            Repeater {
                model: bridge.candidateModel
                delegate: Panel {
                    required property string candidateId
                    required property string name
                    required property string kind
                    required property string rate
                    required property string daily
                    required property string suggestion
                    required property string severity
                    required property string updatedAt
                    Layout.fillWidth: true
                    Layout.preferredHeight: 104
                    theme: root.theme

                    RowLayout {
                        anchors.fill: parent
                        spacing: 12

                        Rectangle {
                            Layout.preferredWidth: 38
                            Layout.preferredHeight: 38
                            radius: 9
                            color: root.theme.fallbackSoft
                            Image { anchors.centerIn: parent; source: bridge.assetUrl("alert.svg"); sourceSize.width: 20; sourceSize.height: 20 }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            RowLayout {
                                Layout.fillWidth: true
                                Label { Layout.fillWidth: true; text: name; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold; elide: Text.ElideMiddle }
                                StatusPill { theme: root.theme; text: severity; iconName: "clock.svg"; tone: root.theme.fallback; fill: root.theme.fallbackSoft }
                            }
                            Label { text: kind + " · 当前 " + rate + " · 今日 " + daily + " · 更新 " + updatedAt; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                            Label { Layout.fillWidth: true; text: "建议：" + suggestion; color: root.theme.foreground; font.pixelSize: root.theme.metaSize; elide: Text.ElideMiddle }
                        }
                        ActionButton { Layout.alignment: Qt.AlignVCenter | Qt.AlignRight; theme: root.theme; text: "查看并确认"; kind: "primary"; onClicked: bridge.openCandidate(candidateId) }
                    }
                }
            }
        }

        Panel {
            visible: root.viewMode === "pending" && bridge.alertCount === 0
            Layout.fillWidth: true
            Layout.preferredHeight: 190
            theme: root.theme
            ColumnLayout {
                anchors.centerIn: parent
                spacing: 8
                Image { Layout.alignment: Qt.AlignHCenter; source: bridge.assetUrl("check.svg"); sourceSize.width: 32; sourceSize.height: 32 }
                Label { Layout.alignment: Qt.AlignHCenter; text: "没有待处理的高耗提醒"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                Label { Layout.alignment: Qt.AlignHCenter; text: "可切换到“处理历史”恢复误点的忽略记录。"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            }
        }

        ColumnLayout {
            visible: root.viewMode === "history" && bridge.alertHistoryCount > 0
            Layout.fillWidth: true
            spacing: 10

            Repeater {
                model: bridge.alertHistoryModel
                delegate: Panel {
                    required property string candidateId
                    required property string name
                    required property string kind
                    required property string rate
                    required property string daily
                    required property string status
                    required property string statusText
                    required property string createdAt
                    required property string updatedAt
                    required property string ignoredUntil
                    required property bool canRestore
                    Layout.fillWidth: true
                    Layout.preferredHeight: 104
                    theme: root.theme

                    RowLayout {
                        anchors.fill: parent
                        spacing: 12
                        Rectangle {
                            Layout.preferredWidth: 38
                            Layout.preferredHeight: 38
                            radius: 9
                            color: status === "accepted" ? root.theme.campusSoft : root.theme.fallbackSoft
                            Image {
                                anchors.centerIn: parent
                                source: bridge.assetUrl(status === "accepted" ? "check.svg" : "history.svg")
                                sourceSize.width: 20
                                sourceSize.height: 20
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            RowLayout {
                                Layout.fillWidth: true
                                Label { Layout.fillWidth: true; text: name; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold; elide: Text.ElideMiddle }
                                StatusPill {
                                    theme: root.theme
                                    text: statusText
                                    iconName: status === "accepted" ? "check.svg" : "history.svg"
                                    tone: status === "accepted" ? root.theme.campus : root.theme.fallback
                                    fill: status === "accepted" ? root.theme.campusSoft : root.theme.fallbackSoft
                                }
                            }
                            Label { text: kind + " · 当前 " + rate + " · 今日 " + daily; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                            Label { text: "首次触发 " + createdAt + " · 最近证据 " + updatedAt + (ignoredUntil === "—" ? "" : " · " + ignoredUntil); color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                        }
                        ActionButton {
                            visible: canRestore
                            Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
                            theme: root.theme
                            text: "恢复提醒"
                            iconName: "undo.svg"
                            compact: true
                            onClicked: bridge.restoreCandidate(candidateId)
                        }
                    }
                }
            }
        }

        Panel {
            visible: root.viewMode === "history" && bridge.alertHistoryCount === 0
            Layout.fillWidth: true
            Layout.preferredHeight: 160
            theme: root.theme
            ColumnLayout {
                anchors.centerIn: parent
                spacing: 8
                Image { Layout.alignment: Qt.AlignHCenter; source: bridge.assetUrl("history.svg"); sourceSize.width: 32; sourceSize.height: 32 }
                Label { Layout.alignment: Qt.AlignHCenter; text: "还没有处理历史"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                Label { Layout.alignment: Qt.AlignHCenter; text: "加入、忽略和关闭的候选会保留在这里。"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: 116
            theme: root.theme
            ColumnLayout {
                anchors.fill: parent
                spacing: 7
                Label { text: "提醒规则"; color: root.theme.foreground; font.pixelSize: root.theme.sectionSize; font.weight: Font.DemiBold }
                Label { text: "持续阈值：≥ 1 MB/s 达 60 秒；日累计阈值：≥ 200 MB。"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
                Label { text: "同一候选每天最多提醒一次；可忽略 24 小时或永久忽略，历史中可恢复。"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            }
        }

        Item { Layout.fillWidth: true; Layout.preferredHeight: 8 }
    }
}
