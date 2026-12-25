import { packageFiles } from './vite-package-files.js';

// The licences of the fonts, which `src/app.css` puts in the build: they ask for their text
// beside them. Below `fonts/`.
export const fontLicences = () => [
	packageFiles({
		folder: 'fonts/geist',
		package: '@fontsource-variable/geist',
		files: () => ['LICENSE']
	}),
	packageFiles({
		folder: 'fonts/geist-mono',
		package: '@fontsource-variable/geist-mono',
		files: () => ['LICENSE']
	})
];
