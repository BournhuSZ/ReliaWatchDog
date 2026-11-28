pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Fusion as Fusion
import QtQuick.Layouts

ActionButton {
    id: field
    required property string fieldLabel
    property real timestampMs: NaN
    readonly property bool pickerOpen: picker.visible

    text: Number.isFinite(timestampMs)
        ? qsTr("%1 · %2").arg(fieldLabel).arg(Qt.formatDateTime(new Date(timestampMs), "yyyy-MM-dd HH:mm"))
        : qsTr("%1 · Select date and time").arg(fieldLabel)
    Accessible.name: text
    onClicked: {
        const date = new Date(Number.isFinite(timestampMs) ? timestampMs : Date.now())
        picker.year = date.getFullYear()
        picker.month = date.getMonth()
        picker.day = date.getDate()
        picker.hour = date.getHours()
        picker.minute = date.getMinutes()
        picker.open()
    }

    component FlatButton: Fusion.Button {
        id: flat
        property bool dayCell: false
        implicitHeight: 30
        hoverEnabled: true
        contentItem: Text {
            text: flat.text
            font: flat.font
            color: !flat.enabled ? field.theme.colors.disabledText
                : flat.highlighted ? field.theme.colors.accent : field.theme.text
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Item {
            Rectangle {
                anchors.centerIn: parent
                width: flat.dayCell ? Math.min(parent.width, parent.height) : parent.width
                height: parent.height
                radius: flat.dayCell ? height / 2 : 6
                color: flat.highlighted ? field.theme.colors.accentSurface
                    : flat.down || flat.hovered ? field.theme.colors.buttonHover : "transparent"
                border.width: flat.visualFocus ? 1 : 0
                border.color: field.theme.focus
            }
        }
    }

    component SoftComboBox: Fusion.ComboBox {
        id: combo
        implicitHeight: 30
        background: Rectangle {
            radius: 6
            color: combo.hovered ? field.theme.colors.buttonHover : field.theme.colors.raised
            border.width: combo.visualFocus ? 1 : 0
            border.color: field.theme.focus
        }
    }

    Popup {
        id: picker
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 326
        padding: 14
        modal: true
        focus: true
        margins: 8
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        property int year: new Date().getFullYear()
        property int month: 0
        property int day: 1
        property int hour: 0
        property int minute: 0
        readonly property int offset: (new Date(year, month, 1).getDay() + 6) % 7
        readonly property int lastDay: new Date(year, month + 1, 0).getDate()
        readonly property var localTime: new Date(year, month, day, hour, minute)
        readonly property bool validTime: localTime.getHours() === hour && localTime.getMinutes() === minute
        readonly property var months: Array.from({length: 12}, (_, i) => Qt.formatDate(new Date(2024, i, 1), "MMMM"))
        readonly property var years: Array.from({length: 8030}, (_, i) => String(1970 + i))
        readonly property var hours: Array.from({length: 24}, (_, i) => formatNumber(i))
        readonly property var minutes: Array.from({length: 60}, (_, i) => formatNumber(i))

        function formatNumber(value: int): string {
            return value < 10 ? "0" + value : String(value)
        }

        function selectMonth(nextYear: int, nextMonth: int) {
            const target = new Date(nextYear, nextMonth, 1)
            year = target.getFullYear()
            month = target.getMonth()
            day = Math.min(day, new Date(year, month + 1, 0).getDate())
        }

        background: Rectangle {
            color: field.theme.surface
            border.color: field.theme.border
            radius: field.theme.radius
        }

        contentItem: ColumnLayout {
            spacing: 8
            Label {
                text: qsTr("%1 date and time").arg(field.fieldLabel)
                color: field.theme.heading
                font.bold: true
            }

            RowLayout {
                Layout.fillWidth: true
                FlatButton {
                    text: "‹"
                    Layout.preferredWidth: 30
                    font.pixelSize: 19
                    Accessible.name: qsTr("Previous month")
                    enabled: picker.year > 1970 || picker.month > 0
                    onClicked: picker.selectMonth(picker.year, picker.month - 1)
                }
                SoftComboBox {
                    Layout.fillWidth: true
                    model: picker.months
                    currentIndex: picker.month
                    Accessible.name: qsTr("Month")
                    onActivated: (index) => picker.selectMonth(picker.year, index)
                }
                SoftComboBox {
                    Layout.preferredWidth: 82
                    model: picker.years
                    currentIndex: picker.year - 1970
                    Accessible.name: qsTr("Year")
                    onActivated: (index) => picker.selectMonth(1970 + index, picker.month)
                }
                FlatButton {
                    text: "›"
                    Layout.preferredWidth: 30
                    font.pixelSize: 19
                    Accessible.name: qsTr("Next month")
                    enabled: picker.year < 9999 || picker.month < 11
                    onClicked: picker.selectMonth(picker.year, picker.month + 1)
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 7
                columnSpacing: 0
                rowSpacing: 1
                Repeater {
                    model: 7
                    Label {
                        required property int index
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 0
                        horizontalAlignment: Text.AlignHCenter
                        text: Qt.formatDate(new Date(2024, 0, 1 + index), "ddd")
                        color: field.theme.secondary
                        font.pixelSize: 11
                    }
                }
                Repeater {
                    model: Math.ceil((picker.offset + picker.lastDay) / 7) * 7
                    FlatButton {
                        required property int index
                        readonly property int dateNumber: index - picker.offset + 1
                        readonly property bool inMonth: dateNumber > 0 && dateNumber <= picker.lastDay
                        dayCell: true
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 0
                        horizontalPadding: 0
                        text: inMonth ? String(dateNumber) : ""
                        enabled: inMonth
                        opacity: inMonth ? 1 : 0
                        highlighted: dateNumber === picker.day
                        Accessible.name: inMonth
                            ? Qt.formatDate(new Date(picker.year, picker.month, dateNumber), "dddd, d MMMM yyyy")
                            : ""
                        Accessible.ignored: !inMonth
                        Accessible.checkable: inMonth
                        Accessible.checked: highlighted
                        onClicked: picker.day = dateNumber
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Label { text: qsTr("Time"); color: field.theme.text }
                SoftComboBox {
                    Layout.fillWidth: true
                    model: picker.hours
                    currentIndex: picker.hour
                    Accessible.name: qsTr("Hour")
                    onActivated: (index) => picker.hour = index
                }
                Label { text: ":"; color: field.theme.text }
                SoftComboBox {
                    Layout.fillWidth: true
                    model: picker.minutes
                    currentIndex: picker.minute
                    Accessible.name: qsTr("Minute")
                    onActivated: (index) => picker.minute = index
                }
            }

            Label {
                visible: !picker.validTime
                text: qsTr("This time does not exist in the local time zone.")
                color: field.theme.colors.review
            }
            RowLayout {
                Layout.fillWidth: true
                FlatButton {
                    text: qsTr("Clear")
                    enabled: Number.isFinite(field.timestampMs)
                    onClicked: {
                        field.timestampMs = NaN
                        picker.close()
                    }
                }
                Item { Layout.fillWidth: true }
                FlatButton {
                    text: qsTr("Apply")
                    highlighted: true
                    enabled: picker.validTime
                    onClicked: {
                        field.timestampMs = picker.localTime.getTime()
                        picker.close()
                    }
                }
            }
        }
    }
}
