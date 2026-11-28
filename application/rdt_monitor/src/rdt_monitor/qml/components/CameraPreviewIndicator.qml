import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

Item {
    id: indicator
    required property var theme
    required property string mode
    required property string statusText

    readonly property bool pulsing: mode === "playing" && visible && Window.visibility !== Window.Minimized
    property real illumination: 1
    implicitWidth: 20
    implicitHeight: 20
    Accessible.role: Accessible.Indicator
    Accessible.name: statusText
    ToolTip.visible: statusHover.hovered
    ToolTip.text: statusText

    HoverHandler { id: statusHover }

    Shape {
        anchors.centerIn: parent
        width: 14
        height: width
        scale: Math.max(0, Math.min(indicator.width, indicator.height) - 2) / width
        opacity: indicator.pulsing ? indicator.illumination : 1
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            fillColor: indicator.theme.ink(indicator.mode === "playing" ? "normal"
                : indicator.mode === "paused" ? "review" : "defect")
            strokeColor: "transparent"
            PathSvg {
                path: indicator.mode === "playing" ? "M3 1.5 L12.5 7 L3 12.5 Z"
                    : indicator.mode === "paused" ? "M3 2 H6 V12 H3 Z M8 2 H11 V12 H8 Z"
                    : "M2 2 H12 V12 H2 Z"
            }
        }
    }

    SequentialAnimation on illumination {
        running: indicator.pulsing
        loops: Animation.Infinite
        PauseAnimation { duration: 150 }
        NumberAnimation { from: 1; to: 0.35; duration: 600; easing.type: Easing.InOutSine }
        NumberAnimation { from: 0.35; to: 1; duration: 600; easing.type: Easing.InOutSine }
    }
}
