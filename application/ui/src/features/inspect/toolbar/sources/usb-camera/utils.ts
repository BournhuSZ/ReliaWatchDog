import { UsbCameraSourceConfig } from '../util';

export const getUsbCameraInitialConfig = (projectId: string): UsbCameraSourceConfig => ({
    id: '',
    name: '',
    device_id: 0,
    project_id: projectId,
    source_type: 'usb_camera',
});

const optionalNumber = (value: FormDataEntryValue | null): number | null => {
    const text = typeof value === 'string' ? value.trim() : '';
    return text ? Number(text) : null;
};

const optionalExposure = (value: FormDataEntryValue | null): UsbCameraSourceConfig['exposure'] => {
    if (value === 'auto') return value;
    return value === 'driver' ? null : optionalNumber(value);
};

export const usbCameraBodyFormatter = (formData: FormData): UsbCameraSourceConfig => ({
    id: String(formData.get('id')),
    name: String(formData.get('name')),
    source_type: 'usb_camera',
    project_id: String(formData.get('project_id')),
    device_id: Number(formData.get('device_id')),
    width: optionalNumber(formData.get('width')),
    height: optionalNumber(formData.get('height')),
    capture_fps: optionalNumber(formData.get('capture_fps')),
    exposure: optionalExposure(formData.get('exposure')),
});
