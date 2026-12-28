import { packageFiles } from './vite-package-files.js';

// The API's documentation (`/api/v1/docs`, Swagger UI) loads its script and style from
// `swagger/`. The API names these paths (`SWAGGER_PATH` and `_docs` in the REST adapter's
// `app.py`). Beside them the texts of the licences.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-build.md`.
export const swaggerAssets = () =>
	packageFiles({
		folder: 'swagger',
		package: 'swagger-ui-dist',
		files: () => [
			'swagger-ui-bundle.js',
			'swagger-ui-bundle.js.LICENSE.txt',
			'swagger-ui.css',
			'LICENSE',
			'NOTICE'
		]
	});
