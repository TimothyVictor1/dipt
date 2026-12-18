/**
 * Static export configuration.
 *
 * `output: 'export'` makes `next build` emit a fully static site into `out/`,
 * which the research machine uploads to its host. There is no Node server in
 * production, which is why none of Next.js's server-side features are used.
 * `trailingSlash` keeps clean directory-style URLs on static hosts.
 *
 * `NEXT_PUBLIC_BASE_PATH` is set by `dipt.site_publish` when the site is
 * served from a sub-folder, as GitHub Pages serves a project site from
 * `https://<owner>.github.io/<repo>/`. Empty means the site is at the root.
 */
const basePath = (process.env.NEXT_PUBLIC_BASE_PATH || '').replace(/\/+$/, '');

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'export',
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  ...(basePath ? { basePath } : {}),
  // Set by dipt.site_publish from the site's code, not its data, so a build
  // with new papers but the same code keeps its file names and only the
  // changed pages differ. Without it Next.js picks a random id every build.
  generateBuildId: async () => process.env.DIPT_BUILD_ID || null,
};

module.exports = nextConfig;
