import QtQuick
import QtQuick.Controls

TextField {
    id: control
    required property var theme
    property bool attention: false
    implicitHeight: theme.controlHeight
    selectByMouse: true
    color: enabled ? theme.text : theme.colors.disabledText
    placeholderTextColor: theme.secondary
    selectionColor: theme.colors.accentSurface
    selectedTextColor: theme.text
    background: Rectangle {
        radius: 6
        color: control.enabled ? control.theme.colors.raised : control.theme.colors.disabledSurface
        border.width: control.activeFocus || (control.attention && control.enabled) ? 2 : 1
        border.color: control.activeFocus ? control.theme.focus : control.attention && control.enabled ? control.theme.colors.review : control.theme.border
    }
}
