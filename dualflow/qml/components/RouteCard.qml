import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: root
    required property string title
    required property string subtitle
    required property string routeText
    required property bool online
    property string iconName: "ethernet.svg"
    property color accent: theme.campus
    implicitHeight: 124

    ColumnLayout {
        anchors.fill: parent
        spacing: 9

        RowLayout {
            Layout.fillWidth: true
            spacing: 10

            Rectangle {
                Layout.preferredWidth: 36
                Layout.preferredHeight: 36
                radius: 9
                color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, root.theme.dark ? 0.16 : 0.11)

                Image {
                    anchors.centerIn: parent
                    source: bridge.assetUrl(root.iconName)
                    sourceSize.width: 20
                    sourceSize.height: 20
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Label {
                    text: root.title
                    color: root.theme.foreground
                    font.pixelSize: root.theme.sectionSize
                    font.weight: Font.DemiBold
                }
                Label {
                    text: root.subtitle
                    color: root.theme.muted
                    font.pixelSize: root.theme.metaSize
                }
            }

            StatusPill {
                theme: root.theme
                text: root.online ? "已连接" : "已断开"
                iconName: root.online ? "check.svg" : "alert.svg"
                tone: root.online ? root.accent : root.theme.destructive
                fill: root.online ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.10) : root.theme.destructiveSoft
            }
        }

        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.theme.border }

        Label {
            Layout.fillWidth: true
            text: root.routeText
            color: root.theme.foreground
            font.pixelSize: root.theme.bodySize
            wrapMode: Text.Wrap
        }
    }
}
