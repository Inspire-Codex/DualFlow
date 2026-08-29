import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ScrollView {
    id: root
    objectName: "trafficPage"
    required property var theme
    property string routeFilter: bridge.trafficRouteFilter
    property string timeFilter: bridge.trafficTimeRange
    property bool showCampus: true
    property bool showHotspot: true
    property bool showFallback: true
    clip: true
    contentWidth: availableWidth
    contentHeight: trafficPageContent.implicitHeight
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    component SeriesToggle: Button {
        id: legendControl
        required property var theme
        property color accent: theme.primary
        property string markerText: "●"
        property bool seriesVisible: true
        implicitHeight: 34
        implicitWidth: legendRow.implicitWidth + 22
        focusPolicy: Qt.StrongFocus
        Accessible.name: text + (seriesVisible ? "，已显示" : "，已隐藏")
        contentItem: RowLayout {
            id: legendRow
            spacing: 7
            Label { text: legendControl.markerText; color: legendControl.accent; font.pixelSize: 13; font.weight: Font.Bold }
            Label { text: legendControl.text; color: legendControl.seriesVisible ? legendControl.theme.foreground : legendControl.theme.muted; font.pixelSize: legendControl.theme.metaSize; font.weight: Font.Medium }
        }
        background: Rectangle {
            radius: 8
            color: legendControl.hovered ? legendControl.theme.surfaceHover : legendControl.theme.surfaceElevated
            border.width: legendControl.activeFocus ? 2 : 1
            border.color: legendControl.activeFocus ? legendControl.theme.focusRing : (legendControl.seriesVisible ? legendControl.accent : legendControl.theme.border)
            opacity: legendControl.seriesVisible ? 1 : 0.62
        }
    }

    Connections {
        target: bridge
        function onPageIndexChanged() {
            if (bridge.pageIndex === 1 && root.contentItem)
                root.contentItem.contentY = 0
        }
    }

    ColumnLayout {
        id: trafficPageContent
        width: root.availableWidth
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                spacing: 2
                Label { text: "流量"; color: root.theme.foreground; font.pixelSize: root.theme.titleSize; font.weight: Font.DemiBold }
                Label { text: "按物理出口核对用量；账本不保存 URL 正文或认证信息"; color: root.theme.muted; font.pixelSize: root.theme.bodySize }
            }
            Item { Layout.fillWidth: true }
            ActionButton { theme: root.theme; text: "导出 CSV"; iconName: "database.svg"; compact: true; onClicked: bridge.exportCsv() }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label { text: "指标"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            Repeater {
                model: [
                    { key: "rate", label: "平均吞吐" },
                    { key: "bucket", label: "区间用量" },
                    { key: "cumulative", label: "累计用量" }
                ]
                ActionButton {
                    required property var modelData
                    theme: root.theme
                    text: modelData.label
                    kind: bridge.trafficMetric === modelData.key ? "primary" : "secondary"
                    compact: true
                    onClicked: bridge.setTrafficMetric(modelData.key)
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle { width: 1; height: 24; color: root.theme.border }
            Label { text: "范围"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            Repeater {
                model: [
                    { key: "today", label: "今日" },
                    { key: "7d", label: "7 天" },
                    { key: "30d", label: "30 天" }
                ]
                ActionButton {
                    required property var modelData
                    theme: root.theme
                    text: modelData.label
                    kind: root.timeFilter === modelData.key ? "primary" : "secondary"
                    compact: true
                    onClicked: {
                        root.timeFilter = modelData.key
                        bridge.setTrafficTimeRange(modelData.key)
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label { text: "排行出口"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
            Repeater {
                model: [
                    { key: "all", label: "全部" },
                    { key: "campus", label: "校园网" },
                    { key: "hotspot", label: "手机热点" },
                    { key: "fallback", label: "临时回退" }
                ]
                ActionButton {
                    required property var modelData
                    theme: root.theme
                    text: modelData.label
                    kind: root.routeFilter === modelData.key ? "primary" : "secondary"
                    compact: true
                    onClicked: {
                        root.routeFilter = modelData.key
                        bridge.setTrafficRouteFilter(modelData.key)
                        root.showCampus = modelData.key === "all" || modelData.key === "campus"
                        root.showHotspot = modelData.key === "all" || modelData.key === "hotspot"
                        root.showFallback = modelData.key === "all" || modelData.key === "fallback"
                    }
                }
            }
            Item { Layout.fillWidth: true }
            Label { text: "范围合计 " + bridge.trafficRangeTotal + "  ·  ↓ " + bridge.trafficRangeDownload + "  ·  ↑ " + bridge.trafficRangeUpload; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: 430
            theme: root.theme
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Label {
                            text: bridge.trafficMetric === "rate" ? "平均吞吐趋势" : bridge.trafficMetric === "bucket" ? "区间用量趋势" : "累计用量趋势"
                            color: root.theme.foreground
                            font.pixelSize: root.theme.sectionSize
                            font.weight: Font.DemiBold
                        }
                        Label { text: "基于DualFlow已记录账本；鼠标悬停可查看下载、上传与合计"; color: root.theme.muted; font.pixelSize: 10 }
                    }
                    StatusPill { theme: root.theme; text: bridge.trafficBucketLabel + (bridge.trafficMetric === "rate" ? "平均" : "聚合"); iconName: "clock.svg"; tone: root.theme.muted }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    SeriesToggle { theme: root.theme; text: "校园网"; markerText: "●"; accent: root.theme.campus; seriesVisible: root.showCampus; onClicked: root.showCampus = !root.showCampus }
                    SeriesToggle { theme: root.theme; text: "手机热点代理"; markerText: "■"; accent: root.theme.hotspot; seriesVisible: root.showHotspot; onClicked: root.showHotspot = !root.showHotspot }
                    SeriesToggle { theme: root.theme; text: "临时回退"; markerText: "◆"; accent: root.theme.fallback; seriesVisible: root.showFallback; onClicked: root.showFallback = !root.showFallback }
                    Item { Layout.fillWidth: true }
                }
                TrendChart {
                    objectName: "trafficPageTrendChart"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: root.theme
                    points: bridge.trendPoints
                    metric: bridge.trafficMetric
                    bucketLabel: bridge.trafficBucketLabel
                    showCampus: root.showCampus
                    showHotspot: root.showHotspot
                    showFallback: root.showFallback
                }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: trafficTableContent.implicitHeight + 32
            theme: root.theme

            ColumnLayout {
                id: trafficTableContent
                anchors.fill: parent
                spacing: 0

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 38
                    spacing: 8
                    Label { Layout.fillWidth: true; Layout.minimumWidth: 360; text: "应用 / 域名"; color: root.theme.muted; font.pixelSize: root.theme.metaSize; font.weight: Font.DemiBold }
                    Label { Layout.preferredWidth: 70; text: "类型"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                    Label { Layout.preferredWidth: 100; text: "出口"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                    Label { Layout.preferredWidth: 90; text: "下载"; color: root.theme.muted; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                    Label { Layout.preferredWidth: 80; text: "上传"; color: root.theme.muted; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                    Label { Layout.preferredWidth: 72; text: "状态"; color: root.theme.muted; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: root.theme.border }

                Repeater {
                    id: trafficRepeater
                    model: bridge.trafficModel
                    delegate: Rectangle {
                        required property string name
                        required property string kind
                        required property string route
                        required property string download
                        required property string upload
                        required property string status
                        Layout.fillWidth: true
                        Layout.preferredHeight: 48
                        color: "transparent"

                        RowLayout {
                            anchors.fill: parent
                            spacing: 8
                            Label {
                                id: trafficName
                                Layout.fillWidth: true
                                Layout.minimumWidth: 360
                                text: name
                                color: root.theme.foreground
                                font.pixelSize: root.theme.bodySize
                                font.weight: Font.Medium
                                elide: Text.ElideMiddle
                                ToolTip.visible: trafficNameHover.hovered && trafficName.truncated
                                ToolTip.delay: 450
                                ToolTip.text: name
                                HoverHandler { id: trafficNameHover }
                            }
                            Label { Layout.preferredWidth: 70; text: kind; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                            StatusPill {
                                Layout.preferredWidth: 100
                                theme: root.theme
                                text: route
                                iconName: route === "校园网" ? "ethernet.svg" : "wifi.svg"
                                tone: route === "校园网" ? root.theme.campus : root.theme.hotspot
                                fill: route === "校园网" ? root.theme.campusSoft : root.theme.hotspotSoft
                            }
                            Label { Layout.preferredWidth: 90; text: download; color: root.theme.foreground; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                            Label { Layout.preferredWidth: 80; text: upload; color: root.theme.foreground; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                            Label { Layout.preferredWidth: 72; text: status; color: status === "待确认" ? root.theme.fallback : root.theme.muted; font.pixelSize: root.theme.metaSize; horizontalAlignment: Text.AlignRight }
                        }
                    }
                }
            }
        }

        Item { Layout.fillWidth: true; Layout.preferredHeight: 8 }
    }
}
