import { Inter } from 'next/font/google';
import '@/styles/globals.css';

/*
 * Inter is the OpenAlex UI typeface. next/font downloads it at build time and
 * self-hosts the files in the static export, so there is no runtime request to
 * Google and the site stays GDPR-clean.
 *
 * The font family is published as --font-inter on :root, not on a wrapper
 * element. globals.css defines --ox-font-sans on :root in terms of
 * --font-inter, and a custom property resolves its var() references where it
 * is declared. With --font-inter set only on a wrapper, --ox-font-sans was
 * invalid everywhere and every page fell back to Times New Roman.
 */
const inter = Inter({
  subsets: ['latin'],
  display: 'swap',
});

export default function App({ Component, pageProps }) {
  return (
    <>
      <style jsx global>{`
        :root {
          --font-inter: ${inter.style.fontFamily};
        }
      `}</style>
      <Component {...pageProps} />
    </>
  );
}
