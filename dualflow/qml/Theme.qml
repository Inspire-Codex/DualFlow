import QtQuick

QtObject {
    property string mode: "system"
    property bool systemDark: true
    readonly property bool dark: mode === "dark" || (mode === "system" && systemDark)

    readonly property color background: dark ? "#0B1020" : "#F6F8FC"
    readonly property color surface: dark ? "#121A2B" : "#FFFFFF"
    readonly property color surfaceElevated: dark ? "#182237" : "#F0F4FA"
    readonly property color surfaceHover: dark ? "#1D2940" : "#E8EEF7"
    readonly property color border: dark ? "#28364D" : "#D8E0EC"
    readonly property color foreground: dark ? "#F4F7FB" : "#172033"
    readonly property color muted: dark ? "#9DABC0" : "#617089"
    readonly property color primary: dark ? "#4F8CFF" : "#2563EB"
    readonly property color primarySoft: dark ? "#182D52" : "#E8F0FF"
    readonly property color campus: dark ? "#22C55E" : "#15803D"
    readonly property color campusSoft: dark ? "#123824" : "#E5F7EA"
    readonly property color hotspot: dark ? "#60A5FA" : "#2563EB"
    readonly property color hotspotSoft: dark ? "#172F50" : "#E8F0FF"
    readonly property color fallback: dark ? "#F59E0B" : "#B45309"
    readonly property color fallbackSoft: dark ? "#3B2A0F" : "#FFF4DC"
    readonly property color destructive: dark ? "#EF4444" : "#B91C1C"
    readonly property color destructiveSoft: dark ? "#3A1820" : "#FDEBEC"
    readonly property color focusRing: dark ? "#93C5FD" : "#1D4ED8"
    readonly property color scrim: "#99000000"

    property string fontFamily: "Microsoft YaHei UI"
    readonly property int titleSize: 26
    readonly property int sectionSize: 16
    readonly property int bodySize: 14
    readonly property int metaSize: 12
    readonly property int controlHeight: 36
    readonly property int actionHeight: 40
    readonly property int radius: 12
}
