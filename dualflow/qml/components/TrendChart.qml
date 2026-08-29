import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes

FocusScope {
    id: root
    objectName: "trafficTrendChart"
    required property var theme
    property var points: []
    property string metric: "rate"
    property string bucketLabel: "5 分钟"
    property bool showCampus: true
    property bool showHotspot: true
    property bool showFallback: true
    property int hoveredIndex: -1
    property bool tooltipPinned: false

    readonly property real plotTop: 28
    readonly property real plotRight: 16
    readonly property real plotBottom: 34
    readonly property real unitScale: chooseUnitScale(visibleRawMaximum)
    readonly property string unitText: chooseUnitText(unitScale)
    readonly property var axisSpec: niceAxis(visibleRawMaximum / unitScale, 5)
    readonly property real axisMaximumRaw: axisSpec.maximum * unitScale
    readonly property real plotLeft: Math.max(72, yLabelMetrics.width + 18)
    readonly property real plotWidth: Math.max(1, width - plotLeft - plotRight)
    readonly property real plotHeight: Math.max(1, height - plotTop - plotBottom)
    readonly property real xMinimumMs: points && points.length ? Number(points[0].timestampMs) : 0
    readonly property real xMaximumMs: points && points.length ? Number(points[points.length - 1].timestampMs) : 1
    readonly property real xSpanMs: Math.max(1, xMaximumMs - xMinimumMs)
    readonly property real visibleRawMaximum: calculateVisibleMaximum()
    readonly property bool allSeriesHidden: !showCampus && !showHotspot && !showFallback
    readonly property bool hasPoints: points && points.length > 0
    readonly property real hoverX: hoveredIndex >= 0 ? timeToX(Number(points[hoveredIndex].timestampMs)) : 0

    activeFocusOnTab: true
    Accessible.role: Accessible.Graphic
    Accessible.name: metricTitle() + "；可用鼠标或方向键查看具体时间点"

    TextMetrics {
        id: yLabelMetrics
        font.family: root.theme.fontFamily
        font.pixelSize: 10
        text: root.formatValue(root.axisMaximumRaw)
    }

    function metricTitle() {
        if (metric === "cumulative")
            return "累计用量（" + unitText + "）"
        if (metric === "bucket")
            return "区间用量（" + unitText + "/" + bucketLabel + "）"
        return "平均吞吐（" + unitText + "）"
    }

    function seriesValue(point, key) {
        return Number(point && point[key] !== undefined ? point[key] : 0)
    }

    function seriesUpload(point, key) {
        return Number(point && point[key + "Upload"] !== undefined ? point[key + "Upload"] : 0)
    }

    function seriesDownload(point, key) {
        return Number(point && point[key + "Download"] !== undefined ? point[key + "Download"] : 0)
    }

    function calculateVisibleMaximum() {
        var maximum = 0
        if (!points)
            return maximum
        for (var index = 0; index < points.length; ++index) {
            if (showCampus)
                maximum = Math.max(maximum, seriesValue(points[index], "campus"))
            if (showHotspot)
                maximum = Math.max(maximum, seriesValue(points[index], "hotspot"))
            if (showFallback)
                maximum = Math.max(maximum, seriesValue(points[index], "fallback"))
        }
        return maximum
    }

    function chooseUnitScale(maximum) {
        if (maximum >= Math.pow(1024, 4)) return Math.pow(1024, 4)
        if (maximum >= Math.pow(1024, 3)) return Math.pow(1024, 3)
        if (maximum >= Math.pow(1024, 2)) return Math.pow(1024, 2)
        if (maximum >= 1024) return 1024
        return 1
    }

    function chooseUnitText(scale) {
        var suffix = metric === "rate" ? "/s" : ""
        if (scale >= Math.pow(1024, 4)) return "TiB" + suffix
        if (scale >= Math.pow(1024, 3)) return "GiB" + suffix
        if (scale >= Math.pow(1024, 2)) return "MiB" + suffix
        if (scale >= 1024) return "KiB" + suffix
        return "B" + suffix
    }

    function niceAxis(maximum, targetIntervals) {
        if (!(maximum > 0))
            return { step: 1, maximum: 5, tickCount: 5 }
        var rough = maximum / targetIntervals
        var power = Math.pow(10, Math.floor(Math.log(rough) / Math.LN10))
        var fraction = rough / power
        var niceFraction = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10
        var step = niceFraction * power
        var niceMaximum = Math.ceil(maximum / step) * step
        return { step: step, maximum: niceMaximum, tickCount: Math.max(1, Math.round(niceMaximum / step)) }
    }

    function formatValue(raw) {
        var value = Number(raw) / unitScale
        var digits = value >= 100 ? 0 : value >= 10 ? 1 : 2
        return value.toFixed(digits) + " " + unitText
    }

    function timeToX(timestampMs) {
        return plotLeft + (Number(timestampMs) - xMinimumMs) / xSpanMs * plotWidth
    }

    function valueToY(raw) {
        if (!(axisMaximumRaw > 0))
            return plotTop + plotHeight
        return plotTop + plotHeight * (1 - Math.max(0, Number(raw)) / axisMaximumRaw)
    }

    function seriesPath(key) {
        var path = []
        if (!points)
            return path
        for (var index = 0; index < points.length; ++index)
            path.push(Qt.point(timeToX(points[index].timestampMs), valueToY(seriesValue(points[index], key))))
        return path
    }

    function xLabel(timestampMs) {
        var format = xSpanMs <= 36 * 60 * 60 * 1000 ? "HH:mm" : "MM-dd"
        return Qt.formatDateTime(new Date(timestampMs), format)
    }

    function fullTime(timestampMs) {
        return Qt.formatDateTime(new Date(timestampMs), "yyyy-MM-dd HH:mm:ss")
    }

    function nearestPointIndex(timestampMs) {
        if (!points || !points.length)
            return -1
        var low = 0
        var high = points.length - 1
        while (low < high) {
            var middle = Math.floor((low + high) / 2)
            if (Number(points[middle].timestampMs) < timestampMs)
                low = middle + 1
            else
                high = middle
        }
        if (low > 0) {
            var previous = Number(points[low - 1].timestampMs)
            var current = Number(points[low].timestampMs)
            if (Math.abs(previous - timestampMs) <= Math.abs(current - timestampMs))
                return low - 1
        }
        return low
    }

    function updateHover(pointerX) {
        if (!hasPoints || pointerX < plotLeft || pointerX > plotLeft + plotWidth)
            return
        var timestamp = xMinimumMs + (pointerX - plotLeft) / plotWidth * xSpanMs
        hoveredIndex = nearestPointIndex(timestamp)
    }

    function moveHover(delta) {
        if (!hasPoints)
            return
        var base = hoveredIndex < 0 ? (delta > 0 ? 0 : points.length - 1) : hoveredIndex + delta
        hoveredIndex = Math.max(0, Math.min(points.length - 1, base))
        tooltipPinned = true
    }

    Repeater {
        model: root.axisSpec.tickCount + 1
        delegate: Item {
            required property int index
            x: 0
            y: root.plotTop + root.plotHeight * index / Math.max(1, root.axisSpec.tickCount)
            width: root.width
            height: 1
            Rectangle { x: root.plotLeft; width: root.plotWidth; height: 1; color: root.theme.border }
            Label {
                width: root.plotLeft - 8
                anchors.verticalCenter: parent.verticalCenter
                text: root.formatValue(root.axisMaximumRaw * (root.axisSpec.tickCount - index) / root.axisSpec.tickCount)
                color: root.theme.muted
                font.pixelSize: 10
                horizontalAlignment: Text.AlignRight
            }
        }
    }

    Label {
        x: root.plotLeft
        y: 0
        text: root.metricTitle()
        color: root.theme.muted
        font.pixelSize: 10
        font.weight: Font.DemiBold
    }

    Repeater {
        id: xTicks
        model: Math.max(3, Math.min(7, Math.floor(root.plotWidth / 120)))
        delegate: Label {
            required property int index
            readonly property real timestampMs: root.xMinimumMs + root.xSpanMs * index / Math.max(1, xTicks.count - 1)
            x: root.timeToX(timestampMs) - width / 2
            y: root.height - 20
            width: 58
            text: root.xLabel(timestampMs)
            color: root.theme.muted
            font.pixelSize: 10
            horizontalAlignment: Text.AlignHCenter
        }
    }

    Shape {
        anchors.fill: parent
        visible: root.showCampus && root.hasPoints
        antialiasing: true
        ShapePath {
            strokeColor: root.theme.campus
            strokeWidth: 2
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathPolyline { path: root.seriesPath("campus") }
        }
    }

    Shape {
        anchors.fill: parent
        visible: root.showHotspot && root.hasPoints
        antialiasing: true
        ShapePath {
            strokeColor: root.theme.hotspot
            strokeWidth: 2
            fillColor: "transparent"
            strokeStyle: ShapePath.DashLine
            dashPattern: [6, 3]
            PathPolyline { path: root.seriesPath("hotspot") }
        }
    }

    Shape {
        anchors.fill: parent
        visible: root.showFallback && root.hasPoints
        antialiasing: true
        ShapePath {
            strokeColor: root.theme.fallback
            strokeWidth: 2
            fillColor: "transparent"
            strokeStyle: ShapePath.DashLine
            dashPattern: [2, 3]
            PathPolyline { path: root.seriesPath("fallback") }
        }
    }

    Rectangle {
        visible: root.hoveredIndex >= 0
        x: root.hoverX
        y: root.plotTop
        width: 1
        height: root.plotHeight
        color: root.theme.muted
        opacity: 0.7
    }

    Repeater {
        model: [
            { key: "campus", visible: root.showCampus, color: root.theme.campus, shape: "circle" },
            { key: "hotspot", visible: root.showHotspot, color: root.theme.hotspot, shape: "square" },
            { key: "fallback", visible: root.showFallback, color: root.theme.fallback, shape: "diamond" }
        ]
        delegate: Rectangle {
            required property var modelData
            visible: root.hoveredIndex >= 0 && modelData.visible
            width: 9
            height: 9
            radius: modelData.shape === "circle" ? 5 : 1
            rotation: modelData.shape === "diamond" ? 45 : 0
            x: root.hoverX - width / 2
            y: root.valueToY(root.seriesValue(root.points[root.hoveredIndex], modelData.key)) - height / 2
            color: root.theme.surface
            border.width: 2
            border.color: modelData.color
        }
    }

    Rectangle {
        id: tooltip
        visible: root.hoveredIndex >= 0 && root.hasPoints
        width: 292
        height: tooltipColumn.implicitHeight + 20
        radius: 9
        color: root.theme.surfaceElevated
        border.width: 1
        border.color: root.theme.border
        x: Math.max(root.plotLeft, Math.min(root.width - width - 8, root.hoverX + 14 + width > root.width ? root.hoverX - width - 14 : root.hoverX + 14))
        y: root.plotTop + 8
        z: 20

        ColumnLayout {
            id: tooltipColumn
            anchors.fill: parent
            anchors.margins: 10
            spacing: 5
            Label {
                Layout.fillWidth: true
                text: root.hoveredIndex >= 0 ? root.fullTime(root.points[root.hoveredIndex].timestampMs) : ""
                color: root.theme.foreground
                font.pixelSize: root.theme.metaSize
                font.weight: Font.DemiBold
            }
            Label {
                Layout.fillWidth: true
                text: root.hoveredIndex >= 0
                      ? root.fullTime(root.points[root.hoveredIndex].bucketStartMs) + " — " + root.fullTime(root.points[root.hoveredIndex].bucketEndMs)
                      : ""
                color: root.theme.muted
                font.pixelSize: 10
                elide: Text.ElideRight
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.theme.border }
            ColumnLayout {
                visible: root.showCampus
                Layout.fillWidth: true
                spacing: 1
                Label { text: "● 校园网  " + (root.hoveredIndex >= 0 ? root.formatValue(root.seriesValue(root.points[root.hoveredIndex], "campus")) : ""); color: root.theme.campus; font.pixelSize: root.theme.metaSize; font.weight: Font.DemiBold }
                Label { text: root.hoveredIndex >= 0 ? "↓ " + root.formatValue(root.seriesDownload(root.points[root.hoveredIndex], "campus")) + " · ↑ " + root.formatValue(root.seriesUpload(root.points[root.hoveredIndex], "campus")) : ""; color: root.theme.muted; font.pixelSize: 10 }
            }
            ColumnLayout {
                visible: root.showHotspot
                Layout.fillWidth: true
                spacing: 1
                Label { text: "■ 手机热点代理  " + (root.hoveredIndex >= 0 ? root.formatValue(root.seriesValue(root.points[root.hoveredIndex], "hotspot")) : ""); color: root.theme.hotspot; font.pixelSize: root.theme.metaSize; font.weight: Font.DemiBold }
                Label { text: root.hoveredIndex >= 0 ? "↓ " + root.formatValue(root.seriesDownload(root.points[root.hoveredIndex], "hotspot")) + " · ↑ " + root.formatValue(root.seriesUpload(root.points[root.hoveredIndex], "hotspot")) : ""; color: root.theme.muted; font.pixelSize: 10 }
            }
            ColumnLayout {
                visible: root.showFallback
                Layout.fillWidth: true
                spacing: 1
                Label { text: "◆ 临时回退  " + (root.hoveredIndex >= 0 ? root.formatValue(root.seriesValue(root.points[root.hoveredIndex], "fallback")) : ""); color: root.theme.fallback; font.pixelSize: root.theme.metaSize; font.weight: Font.DemiBold }
                Label { text: root.hoveredIndex >= 0 ? "↓ " + root.formatValue(root.seriesDownload(root.points[root.hoveredIndex], "fallback")) + " · ↑ " + root.formatValue(root.seriesUpload(root.points[root.hoveredIndex], "fallback")) : ""; color: root.theme.muted; font.pixelSize: 10 }
            }
        }
    }

    Label {
        anchors.centerIn: parent
        visible: !root.hasPoints || root.allSeriesHidden
        text: root.allSeriesHidden ? "所有曲线均已隐藏，请点击图例重新显示" : "此时间范围暂无流量记录"
        color: root.theme.muted
        font.pixelSize: root.theme.metaSize
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        preventStealing: false
        onPositionChanged: mouse => root.updateHover(mouse.x)
        onExited: {
            if (!root.tooltipPinned)
                root.hoveredIndex = -1
        }
        onClicked: mouse => {
            root.updateHover(mouse.x)
            root.tooltipPinned = !root.tooltipPinned
            root.forceActiveFocus()
        }
    }

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Left)
            root.moveHover(-1)
        else if (event.key === Qt.Key_Right)
            root.moveHover(1)
        else if (event.key === Qt.Key_Home && root.hasPoints) {
            root.hoveredIndex = 0
            root.tooltipPinned = true
        } else if (event.key === Qt.Key_End && root.hasPoints) {
            root.hoveredIndex = root.points.length - 1
            root.tooltipPinned = true
        } else if (event.key === Qt.Key_Escape) {
            root.tooltipPinned = false
            root.hoveredIndex = -1
        } else {
            event.accepted = false
            return
        }
        event.accepted = true
    }
}
