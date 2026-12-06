# Golden Synthetic Orders

## Setup
1. `docker compose up -d db`
2. `npm ci`
3. `npm run migrate`
4. `npm run dev`

## Test
`npm test` (unit) and `npm run e2e` (Playwright).

## Environment
DATABASE_URL, JWT_PUBLIC_KEY, S3_BUCKET, S3_ENDPOINT.
