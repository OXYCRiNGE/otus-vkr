FROM node:22-alpine AS assets
WORKDIR /build
RUN npm install --ignore-scripts --no-audit --no-fund --save-exact keycloak-js@26.2.0
FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html app.js style.css /usr/share/nginx/html/
COPY --from=assets /build/node_modules/keycloak-js/lib/keycloak.js /usr/share/nginx/html/keycloak.js
EXPOSE 8080
