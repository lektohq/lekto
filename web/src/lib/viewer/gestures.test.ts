import { describe, expect, it, vi } from 'vitest';
import { zoomGestures } from './gestures.ts';

function setup(zoom = 1) {
	const node = document.createElement('div');
	const zoomTo = vi.fn();
	const detach = zoomGestures({ zoom: () => zoom, zoomTo })(node);
	return { node, zoomTo, detach };
}

describe('zoom gestures', () => {
	it('zooms with Ctrl or ⌘ and the wheel, around the pointer, and keeps the browser out', () => {
		const { node, zoomTo } = setup();
		const event = new WheelEvent('wheel', {
			deltaY: -100,
			ctrlKey: true,
			clientX: 40,
			clientY: 60,
			cancelable: true
		});
		node.dispatchEvent(event);
		expect(event.defaultPrevented).toBe(true);
		expect(zoomTo).toHaveBeenCalledWith(Math.exp(0.4), { x: 40, y: 60 });
		node.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, metaKey: true, cancelable: true }));
		expect(zoomTo).toHaveBeenLastCalledWith(Math.exp(-0.4), { x: 0, y: 0 });
	});

	it('goes on from the zoom of the moment', () => {
		let zoom = 1;
		const node = document.createElement('div');
		zoomGestures({ zoom: () => zoom, zoomTo: (next) => (zoom = next) })(node);
		for (let turn = 0; turn < 2; turn++)
			node.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, ctrlKey: true }));
		expect(zoom).toBeCloseTo(Math.exp(0.8));
	});

	it('leaves plain scrolling alone', () => {
		const { node, zoomTo } = setup();
		const event = new WheelEvent('wheel', { deltaY: 100, cancelable: true });
		node.dispatchEvent(event);
		expect(event.defaultPrevented).toBe(false);
		expect(zoomTo).not.toHaveBeenCalled();
	});

	it('follows Safari’s pinch from the zoom it started at, and keeps the browser out', () => {
		const { node, zoomTo } = setup(0.5);
		const gesture = (type: string, scale: number) =>
			Object.assign(new Event(type, { cancelable: true }), { scale, clientX: 10, clientY: 20 });
		const [start, change] = [gesture('gesturestart', 1), gesture('gesturechange', 2)];
		node.dispatchEvent(start);
		node.dispatchEvent(change);
		expect(zoomTo).toHaveBeenLastCalledWith(1, { x: 10, y: 20 });
		expect([start.defaultPrevented, change.defaultPrevented]).toEqual([true, true]);
	});

	it('follows two fingers by how far they spread, around the middle between them', () => {
		const { node, zoomTo } = setup(1.5);
		const fingers = (type: string, ...at: [number, number][]) =>
			Object.assign(new Event(type, { cancelable: true }), {
				touches: at.map(([clientX, clientY]) => ({ clientX, clientY }))
			});
		node.dispatchEvent(fingers('touchstart', [40, 0], [40, 100]));
		const move = fingers('touchmove', [40, 0], [40, 200]);
		node.dispatchEvent(move);
		expect(zoomTo).toHaveBeenLastCalledWith(3, { x: 40, y: 100 });
		expect(move.defaultPrevented).toBe(true);
	});

	it('stops listening when it is detached', () => {
		const { node, zoomTo, detach } = setup();
		detach?.();
		node.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, ctrlKey: true, cancelable: true }));
		expect(zoomTo).not.toHaveBeenCalled();
	});
});
