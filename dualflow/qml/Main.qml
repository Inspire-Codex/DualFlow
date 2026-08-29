import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ApplicationWindow {
    id: window
    objectName: "dualFlowMainWindow"
    width: 1240
    height: 800
    minimumWidth: 1100
    minimumHeight: 720
    visible: true
    title: "DualFlow · 双网白名单分流"
    color: theme.background
    font.family: theme.fontFamily

    Theme {
        id: theme
        mode: bridge.themeMode
        systemDark: bridge.systemDark
        fontFamily: bridge.uiFontFamily
    }

    onClosing: function(close) {
        if (bridge.trayAvailable) {
            close.accepted = false
            window.hide()
        }
    }

    Shortcut { sequence: "Ctrl+1"; onActivated: bridge.navigate(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: bridge.navigate(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: bridge.navigate(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: bridge.navigate(3) }
    Shortcut { sequence: "Ctrl+5"; onActivated: bridge.navigate(4) }
    Shortcut { sequence: StandardKey.Refresh; onActivated: bridge.refresh() }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.preferredWidth: 216
            Layout.fillHeight: true
            color: theme.surface
            border.width: 0

            Rectangle {
                anchors.right: parent.right
                width: 1
                height: parent.height
                color: theme.border
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 54
                    spacing: 10

                    Image {
                        source: bridge.assetUrl("app.svg")
                        sourceSize.width: 34
                        sourceSize.height: 34
                        Layout.preferredWidth: 34
                        Layout.preferredHeight: 34
                        Accessible.name: "DualFlow 标志"
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Label { text: bridge.productName; color: theme.foreground; font.pixelSize: 17; font.weight: Font.Bold }
                        Label { text: "双网白名单分流"; color: theme.muted; font.pixelSize: 11 }
                    }
                }

                Item { Layout.fillWidth: true; Layout.preferredHeight: 8 }

                SidebarButton { Layout.fillWidth: true; theme: theme; text: "概览"; iconName: "home.svg"; selected: bridge.pageIndex === 0; onClicked: bridge.navigate(0) }
                SidebarButton { Layout.fillWidth: true; theme: theme; text: "流量"; iconName: "traffic.svg"; selected: bridge.pageIndex === 1; onClicked: bridge.navigate(1) }
                SidebarButton { Layout.fillWidth: true; theme: theme; text: "规则"; iconName: "rules.svg"; selected: bridge.pageIndex === 2; onClicked: bridge.navigate(2) }
                SidebarButton { Layout.fillWidth: true; theme: theme; text: "提醒"; iconName: "bell.svg"; badge: bridge.alertCount; selected: bridge.pageIndex === 3; onClicked: bridge.navigate(3) }
                SidebarButton { Layout.fillWidth: true; theme: theme; text: "设置"; iconName: "settings.svg"; selected: bridge.pageIndex === 4; onClicked: bridge.navigate(4) }

                Item { Layout.fillHeight: true }

                Rectangle {
                    visible: bridge.pendingReload
                    Layout.fillWidth: true
                    Layout.preferredHeight: 60
                    radius: 9
                    color: theme.fallbackSoft
                    border.width: 1
                    border.color: theme.fallback
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 8
                        Image { source: bridge.assetUrl("alert.svg"); sourceSize.width: 17; sourceSize.height: 17 }
                        Label {
                            Layout.fillWidth: true
                            text: "规则待手动重载"
                            color: theme.fallback
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                            wrapMode: Text.Wrap
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 94
                    radius: 9
                    color: theme.surfaceElevated
                    border.width: 1
                    border.color: theme.border

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 5
                        RowLayout {
                            Layout.fillWidth: true
                            Image { source: bridge.assetUrl("ethernet.svg"); sourceSize.width: 15; sourceSize.height: 15 }
                            Label { Layout.fillWidth: true; text: "校园网"; color: theme.muted; font.pixelSize: 11 }
                            Label { text: bridge.campusOnline ? "已连接" : "已断开"; color: bridge.campusOnline ? theme.campus : theme.destructive; font.pixelSize: 11; font.weight: Font.DemiBold }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Image { source: bridge.assetUrl("wifi.svg"); sourceSize.width: 15; sourceSize.height: 15 }
                            Label { Layout.fillWidth: true; text: "手机热点代理"; color: theme.muted; font.pixelSize: 11 }
                            Label { text: bridge.hotspotOnline ? "可用" : "不可用"; color: bridge.hotspotOnline ? theme.hotspot : theme.destructive; font.pixelSize: 11; font.weight: Font.DemiBold }
                        }
                        RowLayout {
                            visible: bridge.fallbackActive
                            Layout.fillWidth: true
                            Image { source: bridge.assetUrl("clock.svg"); sourceSize.width: 15; sourceSize.height: 15 }
                            Label { Layout.fillWidth: true; text: "临时回退"; color: theme.muted; font.pixelSize: 11 }
                            Label { text: bridge.fallbackText; color: theme.fallback; font.pixelSize: 11; font.weight: Font.DemiBold }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "v" + bridge.version; color: theme.muted; font.pixelSize: 10 }
                    Label { text: "Ctrl+1…5"; color: theme.muted; font.pixelSize: 10 }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: theme.background

            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: 24
                anchors.rightMargin: 24
                anchors.topMargin: 14
                anchors.bottomMargin: 12
                spacing: 10

                Rectangle {
                    visible: bridge.demoMode
                    Layout.fillWidth: true
                    Layout.preferredHeight: 34
                    radius: 8
                    color: theme.primarySoft
                    border.width: 1
                    border.color: theme.primary
                    Accessible.role: Accessible.StaticText
                    Accessible.name: "受控演示模式，未写入真实网络配置"

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8
                        Image { source: bridge.assetUrl("alert.svg"); sourceSize.width: 15; sourceSize.height: 15 }
                        Label { Layout.fillWidth: true; text: "受控演示数据 · 未写入真实网络配置"; color: theme.foreground; font.pixelSize: 11; font.weight: Font.DemiBold }
                        Label { text: bridge.statusMessage; color: theme.muted; font.pixelSize: 11; elide: Text.ElideRight }
                    }
                }

                StackLayout {
                    id: pageStack
                    objectName: "pageStack"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: bridge.pageIndex

                    OverviewPage { theme: theme }
                    TrafficPage { theme: theme }
                    RulesPage { theme: theme }
                    AlertsPage { theme: theme }
                    SettingsPage { theme: theme }
                }
            }
        }
    }

    Dialog {
        id: fallbackDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 520
        height: 430
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        padding: 0
        Overlay.modal: Rectangle { color: theme.scrim }
        background: Rectangle { color: theme.surface; radius: 12; border.width: 1; border.color: theme.border }

        contentItem: ColumnLayout {
            anchors.fill: parent
            anchors.margins: 22
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Label { text: "临时使用手机热点"; color: theme.foreground; font.pixelSize: 20; font.weight: Font.DemiBold }
                    Label { text: "仅限校园白名单；到期、超额或网线恢复后自动撤销"; color: theme.muted; font.pixelSize: theme.metaSize }
                }
                ActionButton { theme: theme; text: "关闭"; compact: true; onClicked: fallbackDialog.close() }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 58
                radius: 9
                color: theme.fallbackSoft
                border.width: 1
                border.color: theme.fallback
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    Image { source: bridge.assetUrl("alert.svg"); sourceSize.width: 19; sourceSize.height: 19 }
                    Label { Layout.fillWidth: true; text: "回退期间，原本应走校园网的高流量会消耗手机流量。正常 Codex 代理流量不计入本次配额。"; color: theme.foreground; font.pixelSize: theme.metaSize; wrapMode: Text.Wrap }
                }
            }

            Label { text: "按时间"; color: theme.foreground; font.pixelSize: theme.sectionSize; font.weight: Font.DemiBold }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: bridge.timeFallbackPresets
                    ActionButton {
                        required property int modelData
                        theme: theme
                        text: modelData + " 分钟"
                        Layout.fillWidth: true
                        onClicked: {
                            bridge.startTimeFallback(modelData)
                            fallbackDialog.close()
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Label { Layout.fillWidth: true; text: "自定义（最多 60 分钟）"; color: theme.muted; font.pixelSize: theme.metaSize }
                SpinBox { id: customMinutes; from: 1; to: 60; value: 10; editable: true; Accessible.name: "自定义回退分钟数" }
                ActionButton { theme: theme; text: "开始"; kind: "warning"; compact: true; onClicked: { bridge.startTimeFallback(customMinutes.value); fallbackDialog.close() } }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
            Label { text: "按流量"; color: theme.foreground; font.pixelSize: theme.sectionSize; font.weight: Font.DemiBold }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: bridge.dataFallbackPresets
                    ActionButton {
                        required property int modelData
                        theme: theme
                        text: modelData + " MB"
                        Layout.fillWidth: true
                        onClicked: {
                            bridge.startDataFallback(modelData)
                            fallbackDialog.close()
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }
    }

    Dialog {
        id: candidateDialog
        objectName: "candidateDialog"
        property var candidate: ({})
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 550
        height: 420
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        padding: 0
        Overlay.modal: Rectangle { color: theme.scrim }
        background: Rectangle { color: theme.surface; radius: 12; border.width: 1; border.color: theme.border }

        Connections {
            target: bridge
            function onAlertsChanged() {
                if (!candidateDialog.visible || !candidateDialog.candidate.candidateId)
                    return
                var latest = bridge.candidateById(candidateDialog.candidate.candidateId)
                if (latest && latest.candidateId)
                    candidateDialog.candidate = latest
            }
        }

        contentItem: ColumnLayout {
            anchors.fill: parent
            anchors.margins: 22
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Label { text: "确认高耗候选"; color: theme.foreground; font.pixelSize: 20; font.weight: Font.DemiBold }
                    Label { text: bridge.demoMode ? "受控演示候选 · 不代表真实本机流量" : "检查证据后再决定是否加入校园白名单"; color: bridge.demoMode ? theme.primary : theme.muted; font.pixelSize: theme.metaSize }
                }
                ActionButton { theme: theme; text: "关闭"; compact: true; onClicked: candidateDialog.close() }
            }

            Panel {
                Layout.fillWidth: true
                Layout.preferredHeight: 212
                theme: theme
                GridLayout {
                    anchors.fill: parent
                    columns: 2
                    columnSpacing: 12
                    rowSpacing: 10
                    Label { text: "候选"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: candidateDialog.candidate.name || "—"; color: theme.foreground; font.pixelSize: theme.bodySize; font.weight: Font.DemiBold; elide: Text.ElideMiddle }
                    Label { text: "最新证据"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: (candidateDialog.candidate.rate || "—") + " · 今日 " + (candidateDialog.candidate.daily || "—"); color: theme.foreground; font.pixelSize: theme.bodySize }
                    Label { text: "最近更新"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: candidateDialog.candidate.updatedAt || "—"; color: theme.foreground; font.pixelSize: theme.metaSize }
                    Label { text: "进程"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: candidateDialog.candidate.processPath || "—"; color: theme.foreground; font.pixelSize: theme.metaSize; elide: Text.ElideMiddle }
                    Label { text: candidateDialog.candidate.kind === "程序" ? "最近域名" : "域名"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: candidateDialog.candidate.host || "—"; color: theme.foreground; font.pixelSize: theme.metaSize; elide: Text.ElideMiddle }
                    Label { text: "建议规则"; color: theme.muted; font.pixelSize: theme.metaSize }
                    Label { Layout.fillWidth: true; text: candidateDialog.candidate.suggestion || "IP-only，不生成规则"; color: theme.primary; font.pixelSize: theme.metaSize; wrapMode: Text.Wrap }
                }
            }

            Label { Layout.fillWidth: true; text: "加入后只写入覆写并显示“等待手动重载”，不会自动重启 Biuuu。"; color: theme.muted; font.pixelSize: theme.metaSize; wrapMode: Text.Wrap }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ActionButton { theme: theme; text: "忽略 24 小时"; onClicked: { bridge.reviewCandidate(candidateDialog.candidate.candidateId, "ignore24h"); candidateDialog.close() } }
                ActionButton { theme: theme; text: "永久忽略"; onClicked: { bridge.reviewCandidate(candidateDialog.candidate.candidateId, "ignore-permanent"); candidateDialog.close() } }
                Item { Layout.fillWidth: true }
                ActionButton { theme: theme; text: "加入校园白名单"; kind: "primary"; enabled: Boolean(candidateDialog.candidate.suggestion); onClicked: { bridge.reviewCandidate(candidateDialog.candidate.candidateId, "add"); candidateDialog.close() } }
            }
        }
    }

    Dialog {
        id: clearLedgerDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 500
        height: 292
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        padding: 0
        Overlay.modal: Rectangle { color: theme.scrim }
        background: Rectangle { color: theme.surface; radius: 12; border.width: 1; border.color: theme.destructive }

        contentItem: ColumnLayout {
            anchors.fill: parent
            anchors.margins: 22
            spacing: 12
            Label { text: "清空本地流量账本？"; color: theme.foreground; font.pixelSize: 20; font.weight: Font.DemiBold }
            Label { Layout.fillWidth: true; text: "将删除连接会话明细、分钟/小时/每日聚合和忽略记录。Biuuu 配置、白名单规则与网络设置不会被删除。"; color: theme.muted; font.pixelSize: theme.bodySize; wrapMode: Text.Wrap }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 52
                radius: 8
                color: theme.destructiveSoft
                border.width: 1
                border.color: theme.destructive
                Label { anchors.fill: parent; anchors.margins: 10; text: "此操作不可撤销。当前账本大小：" + bridge.ledgerSize; color: theme.destructive; font.pixelSize: theme.metaSize; font.weight: Font.DemiBold; verticalAlignment: Text.AlignVCenter; wrapMode: Text.Wrap }
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { theme: theme; text: "取消"; onClicked: clearLedgerDialog.close() }
                ActionButton { theme: theme; text: "确认清空账本"; kind: "danger"; onClicked: { bridge.clearLedger(); clearLedgerDialog.close() } }
            }
        }
    }

    Popup {
        id: toast
        property string heading: ""
        property string message: ""
        parent: Overlay.overlay
        x: parent.width - width - 22
        y: parent.height - height - 22
        width: 410
        height: 82
        padding: 0
        closePolicy: Popup.NoAutoClose
        background: Rectangle { color: theme.surfaceElevated; radius: 10; border.width: 1; border.color: theme.border }
        contentItem: RowLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 10
            Image { source: bridge.assetUrl("check.svg"); sourceSize.width: 20; sourceSize.height: 20 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label { text: toast.heading; color: theme.foreground; font.pixelSize: theme.bodySize; font.weight: Font.DemiBold }
                Label { Layout.fillWidth: true; text: toast.message; color: theme.muted; font.pixelSize: theme.metaSize; elide: Text.ElideRight }
            }
        }
        Timer { id: toastTimer; interval: 4200; onTriggered: toast.close() }
    }

    Connections {
        target: bridge
        function onFallbackDialogRequested() { fallbackDialog.open() }
        function onCandidateReviewRequested(candidate) {
            candidateDialog.candidate = candidate
            candidateDialog.open()
        }
        function onClearLedgerDialogRequested() { clearLedgerDialog.open() }
        function onToastRequested(title, message) {
            toast.heading = title
            toast.message = message
            toast.open()
            toastTimer.restart()
        }
    }
}
