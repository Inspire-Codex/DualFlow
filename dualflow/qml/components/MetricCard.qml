import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: root
    required property string label
    required property string value
    property string detail: ""
    property color accent: theme.primary
    implicitHeight: 92

    ColumnLayout {
        anchors.fill: parent
        spacing: 5

        RowLayout {
            Layout.fillWidth: true
            spacing: 7

            Rectangle {
                Layout.preferredWidth: 8
                Layout.preferredHeight: 8
                radius: 4
                color: root.accent
            }

            Label {
                Layout.fillWidth: true
                text: root.label
                color: root.theme.muted
                font.pixelSize: root.theme.metaSize
            }
        }

        Label {
            text: root.value
            color: root.theme.foreground
            font.pixelSize: 22
            font.weight: Font.DemiBold
        }

        Label {
            visible: root.detail.length > 0
            text: root.detail
            color: root.theme.muted
            font.pixelSize: root.theme.metaSize
        }
    }
}
