// Copyright (C) 2025 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { useRef, useState } from 'react';

import { $api } from '@anomalib-studio/api';
import { ActionButton, Flex, Item, Key, Loading, NumberField, Picker, TextField } from '@geti-ui/ui';
import { Refresh } from '@geti-ui/ui/icons';
import { isEmpty } from 'lodash-es';

import { UsbCameraSourceConfig } from '../util';

type UsbCameraFieldsProps = {
    defaultState: UsbCameraSourceConfig;
};

const findDeviceName = (devices: { id: number; name: string }[], deviceId: number): string | undefined =>
    devices.find(({ id }) => id === deviceId)?.name;

const exposureFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
const exposureOptions = [
    { id: 'driver', label: 'Keep driver setting' },
    { id: 'auto', label: 'Automatic' },
    ...Array.from({ length: 17 }, (_, index) => {
        const step = index - 16;
        return { id: String(step), label: `${exposureFormatter.format(1000 * 2 ** step)} ms` };
    }),
];

export const UsbCameraFields = ({ defaultState }: UsbCameraFieldsProps) => {
    const [width, setWidth] = useState(defaultState.width ?? NaN);
    const [height, setHeight] = useState(defaultState.height ?? NaN);
    const [userOverrideName, setUserOverrideName] = useState<string | null>(
        isEmpty(defaultState.name) ? null : defaultState.name
    );

    const isSystemName = useRef(isEmpty(defaultState.name));

    const {
        data: cameraDevices,
        isLoading,
        isRefetching,
        refetch,
    } = $api.useQuery('get', '/api/system/devices/camera');

    const devices = (cameraDevices ?? []).map((device) => ({ id: device.index, name: device.name }));
    const name = userOverrideName ?? findDeviceName(devices, defaultState.device_id) ?? '';

    const handleNameChange = (value: string) => {
        setUserOverrideName(value);
        isSystemName.current = false;
    };

    const handleSelectionChange = (key: Key | null) => {
        if (key === null) {
            return;
        }

        const deviceName = findDeviceName(devices, Number(key));

        if (deviceName && isSystemName.current) {
            setUserOverrideName(deviceName);
        }
    };

    return (
        <Flex direction='column' gap='size-200'>
            <TextField isHidden label='id' name='id' defaultValue={defaultState?.id} />
            <TextField isHidden label='project_id' name='project_id' defaultValue={defaultState.project_id} />
            <TextField isHidden label='name' name='name' value={name} />
            <TextField
                isRequired
                width='100%'
                label='Name'
                name='name_display'
                value={name}
                onChange={handleNameChange}
            />

            <Flex alignItems='end' gap='size-200'>
                <Picker
                    flex='1'
                    isRequired
                    label='Camera'
                    name='device_id'
                    items={devices}
                    isLoading={isLoading}
                    aria-label='Camera list'
                    defaultSelectedKey={String(defaultState.device_id)}
                    onSelectionChange={handleSelectionChange}
                >
                    {(item) => <Item key={item.id}>{item.name}</Item>}
                </Picker>

                <ActionButton
                    isQuiet
                    onPress={() => refetch()}
                    aria-label='Refresh Cameras'
                    isDisabled={isLoading || isRefetching}
                >
                    {isRefetching ? <Loading mode={'inline'} size='S' /> : <Refresh />}
                </ActionButton>
            </Flex>

            <Flex gap='size-100' wrap>
                <NumberField
                    flex='1'
                    label='Width (px)'
                    name='width'
                    minValue={1}
                    maxValue={16384}
                    step={1}
                    isRequired={Number.isFinite(height)}
                    value={width}
                    onChange={setWidth}
                />
                <NumberField
                    flex='1'
                    label='Height (px)'
                    name='height'
                    minValue={1}
                    maxValue={16384}
                    step={1}
                    isRequired={Number.isFinite(width)}
                    value={height}
                    onChange={setHeight}
                />
            </Flex>
            <NumberField
                label='Capture frame rate (FPS)'
                name='capture_fps'
                minValue={1}
                maxValue={1000}
                step={1}
                defaultValue={defaultState.capture_fps ?? undefined}
                description='Leave blank to use the camera’s default frame rate.'
            />
            <Picker
                label='Exposure (Windows)'
                name='exposure'
                defaultSelectedKey={String(defaultState.exposure ?? 'driver')}
                items={exposureOptions}
                description='Available exposure times depend on the camera driver.'
            >
                {(option) => <Item key={option.id}>{option.label}</Item>}
            </Picker>
        </Flex>
    );
};
