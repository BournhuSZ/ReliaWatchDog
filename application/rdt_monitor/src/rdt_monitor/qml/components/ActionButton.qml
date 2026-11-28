import QtQuick
import QtQuick.Controls

Button {
    id: control
    required property var theme
    property string kind: "neutral"
    property bool attention: false
    property color selectionColor: "transparent"
    readonly property bool hasSelectionColor: selectionColor.a > 0
    readonly property color foreground: {
        if (!enabled) return theme.colors.disabledText
        if (kind === "start") return theme.colors.startText
        if (kind === "stop") return theme.colors.stopText
        return highlighted && !hasSelectionColor ? theme.colors.accent : theme.text
    }
    implicitHeight: theme.controlHeight
    horizontalPadding: 12
    leftPadding: horizontalPadding + (hasSelectionColor ? 12 : 0)
    hoverEnabled: true
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.foreground
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 6
        color: {
            const colors = control.theme.colors
            if (!control.enabled) return colors.disabledSurface
            if (control.kind === "start")
                return control.down ? colors.startPressed : control.hovered ? colors.startHover : colors.start
            if (control.kind === "stop")
                return control.hovered || control.down ? colors.stopHover : colors.stop
            if (control.hasSelectionColor && (control.highlighted || control.down))
                return Qt.tint(colors.button, Qt.rgba(control.selectionColor.r, control.selectionColor.g,
                    control.selectionColor.b, control.down ? 0.3 : control.hovered ? 0.22 : 0.15))
            if (control.down) return colors.buttonPressed
            if (control.highlighted)
                return control.hovered ? Qt.tint(colors.accentSurface, Qt.rgba(0, 0, 0, 0.06)) : colors.accentSurface
            return control.hovered ? colors.buttonHover : colors.button
        }
        border.width: control.visualFocus || (control.enabled
            && (control.attention || (control.hasSelectionColor && control.highlighted))) ? 2 : 1
        border.color: {
            if (control.visualFocus) return control.theme.focus
            if (!control.enabled) return control.theme.border
            if (control.attention) return control.theme.colors.review
            if (control.hasSelectionColor && control.highlighted) return control.selectionColor
            if (control.kind === "start") return control.theme.colors.startBorder
            if (control.kind === "stop") return control.theme.colors.stopBorder
            return control.highlighted ? control.theme.colors.accent : control.theme.border
        }
        Rectangle {
            anchors.left: parent.left
            anchors.leftMargin: control.horizontalPadding
            anchors.verticalCenter: parent.verticalCenter
            width: 8
            height: 8
            radius: 2
            visible: control.hasSelectionColor
            color: control.selectionColor
        }
    }
}
