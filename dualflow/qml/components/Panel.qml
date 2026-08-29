import QtQuick

Rectangle {
    id: root
    required property var theme
    default property alias contentData: content.data
    color: theme.surface
    radius: theme.radius
    border.width: 1
    border.color: theme.border

    Item {
        id: content
        anchors.fill: parent
        anchors.margins: 16
    }
}
