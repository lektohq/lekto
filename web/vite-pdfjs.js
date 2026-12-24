/// <reference types="node" />
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { packageFiles } from './vite-package-files.js';

// PDF.js loads decoders (JBIG2, JPEG 2000, colour profiles), the standard fonts, the character
// maps and the CMYK profile (`iccs`) at run time, from `pdfjs/`.
//
// Why it is built so: `.knowledge/closed/audit-frontend-build.md`.
const FOLDERS = ['wasm', 'standard_fonts', 'cmaps', 'iccs'];

// The sandbox of PDF.js (its JavaScript in forms, on QuickJS) stays out.
const LEFT_OUT = /^(?:quickjs|LICENSE.*QUICKJS)/i;

export const pdfjsAssets = () =>
	packageFiles({
		folder: 'pdfjs',
		package: 'pdfjs-dist',
		files: (root) =>
			FOLDERS.flatMap((folder) =>
				readdirSync(join(root, folder))
					.filter((name) => !LEFT_OUT.test(name))
					.map((name) => `${folder}/${name}`)
			)
	});
