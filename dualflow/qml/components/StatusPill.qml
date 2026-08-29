import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    required property var theme
    property string text: ""
    property string iconName: "check.svg"
    property color tone: theme.muted
    property color fill: theme.surfaceElevated
    implicitWidth: row.implicitWidth + 18
    implicitHeight: 28
    radius: 8
    color: fill
    border.width: 1
    border.color: Qt.rgba(tone.r, tone.g, tone.b, 0.45)
    Accessible.name: text
    Accessible.role: Accessible.StaticText

    RowLayout {
        id: row
        anchors.centerIn: parent
        spacing: 6

        Image {
            source: bridge.assetUrl(root.iconName)
            sourceSize.width: 14
            sourceSize.height: 14
            Layout.preferredWidth: 14
            Layout.preferredHeight: 14
            opacity: 0.92
        }

        Label {
            text: root.text
            color: root.tone
            font.pixelSize: root.theme.metaSize
            font.weight: Font.DemiBold
        }
    }
}
