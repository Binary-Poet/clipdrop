/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        page: '#101014',
        card: '#19191F',
        accent: '#B9F36B',
        body: '#F7F7FA',
        muted: '#92929E',
        danger: '#FF5B86',
        divider: '#303039',
      },
      borderRadius: {
        input: '14px',
        button: '12px',
        card: '16px',
        container: '20px',
      },
      fontFamily: {
        sans: [
          '"DM Sans"',
          '"Noto Sans SC"',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          'Roboto',
          '"Helvetica Neue"',
          'Arial',
          'sans-serif',
        ],
      },
      fontSize: {
        'hero-mobile': ['38px', { lineHeight: '1.14', letterSpacing: '-0.02em' }],
        'hero-desktop': ['60px', { lineHeight: '1.08', letterSpacing: '-0.03em' }],
      },
    },
  },
  plugins: [],
};
