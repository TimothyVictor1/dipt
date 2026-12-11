/**
 * Static export configuration.
 *
 * `output: 'export'` makes `next build` emit a fully static site into `out/`,
 * which the research machine uploads to Netlify. There is no Node server in
 * production, which is why none of Next.js's server-side features are used.
 * `trailingSlash` keeps clean directory-style URLs on static hosts.
 */
/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'export',
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};

module.exports = nextConfig;
