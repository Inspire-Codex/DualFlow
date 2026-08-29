import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Button {
    id: control
    required property var theme
    property string iconName: ""
    property bool selected: false
    property int badge: 0
    implicitHeight: 44
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    hoverEnabled: true
    leftPadding: 12
    rightPadding: 10

    contentItem: RowLayout {
        spacing: 10

        Image {
            source: bridge.assetUrl(control.iconName)
            sourceSize.width: 19
            sourceSize.height: 19
            Layout.preferredWidth: 19
            Layout.preferredHeight: 19
            opacity: control.selected ? 1 : 0.82
        }

        Label {
            Layout.fillWidth: true
            text: control.text
            color: control.selected ? control.theme.foreground : control.theme.muted
            font.pixelSize: control.theme.bodySize
            font.weight: control.selected ? Font.DemiBold : Font.Medium
        }

        Rectangle {
            visible: control.badge > 0
            Layout.preferredWidth: Math.max(22, badgeLabel.implicitWidth + 10)
            Layout.preferredHeight: 22
            radius: 7
            color: control.theme.fallbackSoft
            border.width: 1
            border.color: Qt.rgba(control.theme.fallback.r, control.theme.fallback.g, control.theme.fallback.b, 0.5)

            Label {
                id: badgeLabel
                anchors.centerIn: parent
                text: control.badge
                color: control.theme.fallback
                font.pixelSize: 11
                font.weight: Font.Bold
            }
        }
    }

    background: Rectangle {
        radius: 8
        color: control.selected ? control.theme.primarySoft
               : control.hovered ? control.theme.surfaceHover : "transparent"
        border.width: control.activeFocus ? 2 : 0
        border.color: control.theme.focusRing
        Behavior on color { ColorAnimation { duration: 140 } }

        Rectangle {
            visible: control.selected
            width: 3
            height: 22
            radius: 2
            anchors.left: parent.left
            anchors.leftMargin: 2
            anchors.verticalCenter: parent.verticalCenter
            color: control.theme.primary
        }
    }
}
