import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Button {
    id: control
    required property var theme
    property string kind: "secondary"
    property string iconName: ""
    property bool compact: false
    implicitHeight: theme.actionHeight
    implicitWidth: Math.max(compact ? 84 : 108, contentRow.implicitWidth + 24)
    leftPadding: 12
    rightPadding: 12
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    hoverEnabled: true

    contentItem: RowLayout {
        id: contentRow
        spacing: 7

        Item { Layout.fillWidth: true }

        Image {
            visible: control.iconName.length > 0
            source: visible ? bridge.assetUrl(control.iconName) : ""
            sourceSize.width: 16
            sourceSize.height: 16
            Layout.preferredWidth: visible ? 16 : 0
            Layout.preferredHeight: visible ? 16 : 0
            opacity: control.enabled ? 1 : 0.55
        }

        Label {
            Layout.alignment: Qt.AlignVCenter
            text: control.text
            color: control.kind === "primary" ? "#FFFFFF"
                   : control.kind === "danger" ? control.theme.destructive
                   : control.kind === "warning" ? control.theme.fallback
                   : control.theme.foreground
            font.pixelSize: control.theme.bodySize
            font.weight: control.kind === "primary" ? Font.DemiBold : Font.Medium
            elide: Text.ElideRight
        }

        Item { Layout.fillWidth: true }
    }

    background: Rectangle {
        radius: 8
        color: control.kind === "primary"
               ? (control.down ? Qt.darker(control.theme.primary, 1.15) : control.theme.primary)
               : control.kind === "danger"
                 ? (control.hovered ? control.theme.destructiveSoft : "transparent")
                 : control.kind === "warning"
                   ? (control.hovered ? control.theme.fallbackSoft : "transparent")
                   : (control.hovered || control.down ? control.theme.surfaceHover : control.theme.surfaceElevated)
        border.width: control.activeFocus ? 2 : 1
        border.color: control.activeFocus ? control.theme.focusRing
                      : control.kind === "primary" ? control.theme.primary
                      : control.kind === "danger" ? Qt.rgba(control.theme.destructive.r, control.theme.destructive.g, control.theme.destructive.b, 0.65)
                      : control.kind === "warning" ? Qt.rgba(control.theme.fallback.r, control.theme.fallback.g, control.theme.fallback.b, 0.65)
                      : control.theme.border
        opacity: control.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { duration: 140 } }
    }
}
