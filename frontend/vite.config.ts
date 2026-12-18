import adapter from '@sveltejs/adapter-static'
import {sveltekit} from '@sveltejs/kit/vite'
import {defineConfig} from 'vite'
const backend='http://127.0.0.1:8471'
export default defineConfig({plugins:[sveltekit({adapter:adapter({fallback:'index.html'})})],server:{host:'127.0.0.1',port:5173,strictPort:true,proxy:{'/api':backend,'/oauth':backend}}})
