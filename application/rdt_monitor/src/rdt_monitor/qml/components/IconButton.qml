import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes

ActionButton {
    id: button
    required property string glyph
    property bool showLabel: false
    property bool compact: false

    readonly property var paths: ({
        camera: "M4 5.5 H12 Q13 5.5 13 6.5 V13.5 Q13 14.5 12 14.5 H4 Q3 14.5 3 13.5 V6.5 Q3 5.5 4 5.5 Z M13 8.5 L17 6.5 V13.5 L13 11.5",
        cameraOff: "M7.5 5.5 H12 Q13 5.5 13 6.5 V9.5 L17 7 V13 L15.5 12 M3 7.5 V13.5 Q3 14.5 4 14.5 H12 M3 3 L17 17",
        play: "M6 4 L16 10 L6 16 Z",
        pause: "M7 4.5 V15.5 M13 4.5 V15.5",
        restart: "M4 7 A6.5 6.5 0 1 1 4 13 M4 3.5 V7 H7.5",
        stop: "M5 5 H15 V15 H5 Z",
        timeline: "M4 7 A6.5 6.5 0 1 1 4 13 M4 3.5 V7 H7.5 M10 6.5 V10 L13 11.5",
        previous: "M12.5 4.5 L7 10 L12.5 15.5",
        next: "M7.5 4.5 L13 10 L7.5 15.5",
        map: "M3.5 15.5 V4.5 H16.5 V15.5 Z M3.5 12 L7.5 8 L10.5 11 L13.5 7.5 L16.5 10.5",
        focusPreview: "M3 8 V3 H8 M12 3 H17 V8 M17 12 V17 H12 M8 17 H3 V12",
        restorePreview: "M3 8 H8 V3 M12 3 V8 H17 M17 12 H12 V17 M8 17 V12 H3",
        collapsePanels: "M5 7 L10 12 L15 7 M4 16 H16",
        expandPanels: "M5 10 L10 5 L15 10 M4 16 H16"
    })

    implicitWidth: showLabel ? implicitContentWidth + leftPadding + rightPadding : implicitHeight
    implicitHeight: compact ? 30 : theme.controlHeight
    horizontalPadding: showLabel ? 12 : 0
    verticalPadding: 0
    Accessible.name: text
    ToolTip.visible: hovered || visualFocus
    ToolTip.text: text

    contentItem: Item {
        implicitWidth: contents.implicitWidth
        implicitHeight: contents.implicitHeight

        RowLayout {
            id: contents
            anchors.centerIn: parent
            spacing: 6

            Shape {
                implicitWidth: 20
                implicitHeight: 20
                scale: button.compact ? 0.8 : 1
                preferredRendererType: Shape.CurveRenderer

                ShapePath {
                    strokeColor: button.foreground
                    strokeWidth: 1.65
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    fillColor: button.glyph === "play" || button.glyph === "stop" ? button.foreground : "transparent"
                    PathSvg { path: button.paths[button.glyph] }
                }
            }
            Text {
                visible: button.showLabel
                text: button.text
                font: button.font
                color: button.foreground
                Accessible.ignored: true
            }
        }
    }
}
