/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#060c1a',
          900: '#0b1426',
          800: '#101d36',
          700: '#17294a',
          600: '#1f3763',
        },
      },
    },
  },
  plugins: [],
};
