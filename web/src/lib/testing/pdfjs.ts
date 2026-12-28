/**
 * A stand-in for PDF.js in a test that only needs a file to be there:
 * `vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => import('#lib/testing/pdfjs.ts'))`. Every
 * file opens as two A4 pages that are never drawn.
 */
export const getDocument = () => ({
	promise: Promise.resolve({
		numPages: 2,
		getPage: async () => ({ getViewport: () => ({ width: 595, height: 842 }) })
	}),
	destroy: async () => {}
});
export const GlobalWorkerOptions = { workerSrc: '' };

/** A worker that never starts, so none is kept for the next file (`lib/viewer/pdf.ts`). */
export class PDFWorker {
	port = null;
	destroy() {}
}
