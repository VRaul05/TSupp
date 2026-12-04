# Frontend · React + Vite compilado y servido con Nginx
# Etapa 1: compilar
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# La app habla con el gateway en el mismo origen (/api/v1/...).
ENV VITE_USE_MOCKS=false VITE_API_URL=
RUN npm run build

# Etapa 2: servir
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=6 CMD wget -qO- http://127.0.0.1/ >/dev/null 2>&1 || exit 1
CMD ["nginx", "-g", "daemon off;"]
