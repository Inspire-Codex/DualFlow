import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

Item {
    id: root
    objectName: "overviewPage"
    required property var theme

    ColumnLayout {
        anchors.fill: parent
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            ColumnLayout {
                spacing: 2
                Label {
                    text: "概览"
                    color: root.theme.foreground
                    font.pixelSize: root.theme.titleSize
                    font.weight: Font.DemiBold
                }
                Label {
                    text: "确认两条物理出口、今日用量与需要处理的高耗候选"
                    color: root.theme.muted
                    font.pixelSize: root.theme.bodySize
                }
            }

            Item { Layout.fillWidth: true }

            ActionButton {
                theme: root.theme
                text: bridge.busy ? "读取中" : "刷新状态"
                iconName: "refresh.svg"
                compact: true
                enabled: !bridge.busy
                onClicked: bridge.refresh()
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 12

            RouteCard {
                Layout.fillWidth: true
                theme: root.theme
                title: "校园白名单"
                subtitle: bridge.campusAlias
                routeText: "已选高流量规则 → DUALFLOW-CAMPUS-DIRECT → 以太网 3"
                online: bridge.campusOnline
                iconName: "ethernet.svg"
                accent: root.theme.campus
            }

            RouteCard {
                Layout.fillWidth: true
                theme: root.theme
                title: "代理默认出口"
                subtitle: "Biuuu · WLAN 强绑定"
                routeText: "其余流量 → Biuuu → 手机热点；不会自动回落到校园网"
                online: bridge.hotspotOnline
                iconName: "wifi.svg"
                accent: root.theme.hotspot
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 4
            columnSpacing: 12
            rowSpacing: 12

            MetricCard {
                Layout.fillWidth: true
                theme: root.theme
                label: "今日校园网"
                value: bridge.todayCampus
                detail: "白名单直连"
                accent: root.theme.campus
            }
            MetricCard {
                Layout.fillWidth: true
                theme: root.theme
                label: "今日手机热点"
                value: bridge.todayHotspot
                detail: "代理流量"
                accent: root.theme.hotspot
            }
            MetricCard {
                Layout.fillWidth: true
                theme: root.theme
                label: "已选预设"
                value: String(bridge.activeRuleCount)
                detail: bridge.pendingReload ? "等待手动重载" : "运行态已同步"
                accent: bridge.pendingReload ? root.theme.fallback : root.theme.primary
            }
            MetricCard {
                Layout.fillWidth: true
                theme: root.theme
                label: "未处理提醒"
                value: String(bridge.alertCount)
                detail: bridge.alertCount > 0 ? "建议逐项确认" : "没有待处理项"
                accent: bridge.alertCount > 0 ? root.theme.fallback : root.theme.campus
            }
        }

        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 224
            columns: 3
            columnSpacing: 12
            rowSpacing: 12

            Panel {
                Layout.columnSpan: 2
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: root.theme

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: (bridge.trafficTimeRange === "today" ? "今日" : bridge.trafficTimeRange === "7d" ? "7天" : "30天")
                                  + (bridge.trafficMetric === "rate" ? "平均吞吐" : bridge.trafficMetric === "bucket" ? "区间用量" : "累计用量")
                            color: root.theme.foreground
                            font.pixelSize: root.theme.sectionSize
                            font.weight: Font.DemiBold
                        }
                        RowLayout {
                            spacing: 12
                            Rectangle { width: 18; height: 2; color: root.theme.campus }
                            Label { text: "校园网"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                            Rectangle { width: 18; height: 2; color: root.theme.hotspot }
                            Label { text: "手机热点"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                            Rectangle { width: 18; height: 2; color: root.theme.fallback }
                            Label { text: "临时回退"; color: root.theme.muted; font.pixelSize: root.theme.metaSize }
                        }
                    }

                    TrendChart {
                        objectName: "overviewTrendChart"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        theme: root.theme
                        points: bridge.trendPoints
                        metric: bridge.trafficMetric
                        bucketLabel: bridge.trafficBucketLabel
                        showFallback: true
                    }
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: root.theme

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 10

                    Label {
                        text: "流量排行"
                        color: root.theme.foreground
                        font.pixelSize: root.theme.sectionSize
                        font.weight: Font.DemiBold
                    }

                    Repeater {
                        model: bridge.topAppModel
                        delegate: Item {
                            required property string name
                            required property string subtitle
                            required property string amount
                            required property string route
                            required property double ratio
                            Layout.fillWidth: true
                            Layout.preferredHeight: 42

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 3
                                RowLayout {
                                    Layout.fillWidth: true
                                    Label {
                                        Layout.fillWidth: true
                                        text: name
                                        color: root.theme.foreground
                                        font.pixelSize: root.theme.bodySize
                                        font.weight: Font.Medium
                                        elide: Text.ElideRight
                                    }
                                    Label {
                                        text: amount
                                        color: root.theme.foreground
                                        font.pixelSize: root.theme.metaSize
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    height: 5
                                    radius: 3
                                    color: root.theme.surfaceElevated
                                    Rectangle {
                                        width: parent.width * Math.max(0.04, ratio)
                                        height: parent.height
                                        radius: 3
                                        color: route === "campus" ? root.theme.campus : root.theme.hotspot
                                    }
                                }
                                Label { text: subtitle; color: root.theme.muted; font.pixelSize: 11 }
                            }
                        }
                    }
                }
            }
        }

        Panel {
            Layout.fillWidth: true
            Layout.preferredHeight: 82
            theme: root.theme

            RowLayout {
                anchors.fill: parent
                spacing: 12

                Rectangle {
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 9
                    color: bridge.fallbackActive ? root.theme.fallbackSoft : root.theme.surfaceElevated
                    Image { anchors.centerIn: parent; source: bridge.assetUrl("clock.svg"); sourceSize.width: 20; sourceSize.height: 20 }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Label {
                        text: bridge.fallbackActive
                              ? "临时手机回退正在运行"
                              : (bridge.policyActive ? "双向 fail-closed 已启用" : "双向 fail-closed 尚未生效")
                        color: root.theme.foreground
                        font.pixelSize: root.theme.bodySize
                        font.weight: Font.DemiBold
                    }
                    Label {
                        text: bridge.fallbackActive
                              ? bridge.fallbackText + "；结束后只恢复校园白名单连接"
                              : (bridge.policyActive
                                 ? "校园断开时白名单失败；热点断开时代理失败，互不自动回落"
                                 : "请手动重载覆写、切换规则模式并确认 TUN 已启用")
                        color: root.theme.muted
                        font.pixelSize: root.theme.metaSize
                    }
                }
                ActionButton {
                    theme: root.theme
                    text: bridge.fallbackActive ? "立即结束" : "临时回退…"
                    kind: bridge.fallbackActive ? "warning" : "secondary"
                    onClicked: bridge.fallbackActive ? bridge.stopFallback() : bridge.openFallbackDialog()
                }
            }
        }

    }
}
