/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        linen: {
          50: '#FAF9F5',
          100: '#F3F2EC',
          200: '#E8E6DC',
          300: '#D8D5C8',
        },
        forest: {
          600: '#2A503C',
          700: '#1F3B2C',
          800: '#162A1F',
          50: '#EEF3EF',
          100: '#DDE8DF',
        },
      },
      fontFamily: {
        sans: [
          '-apple-system',
          'BlinkMacSystemFont',
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
          'sans-serif',
        ],
      },
    },
  },
  plugins: [],
}
