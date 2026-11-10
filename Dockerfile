FROM node:20-alpine AS web
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY index.html ./
COPY src ./src
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/agent-requirements.txt ./agent-requirements.txt
RUN pip install --no-cache-dir -r agent-requirements.txt
COPY backend ./backend
COPY --from=web /app/dist ./dist
COPY .env.example ./
EXPOSE 8000
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","8000"]
