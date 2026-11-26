# PulmoScan — Web chẩn đoán viêm phổi qua ảnh X-quang

Web app Flask có: đăng ký/đăng nhập, phân quyền User/Admin, upload ảnh X-quang,
chẩn đoán bằng model AI đã train, lưu lịch sử theo từng người dùng.

## 1. Đặt model vào đúng chỗ

Copy file `pneumonia_model.keras` (đã tải về từ Colab) vào thư mục:

```
pneumonia_webapp/model/pneumonia_model.keras
```

## 2. Chạy thử ở máy local

```bash
cd pneumonia_webapp
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Mở trình duyệt: http://localhost:5000

- Người **đăng ký đầu tiên** sẽ tự động là **Admin**.
- Các người đăng ký sau sẽ là **User** thường.

## 3. Đổi SECRET_KEY trước khi deploy thật

Trong `app.py`, biến `SECRET_KEY` đang để giá trị mặc định — **bắt buộc đổi**
trước khi public, bằng cách đặt biến môi trường:

```bash
export SECRET_KEY="chuoi-bat-ky-dai-va-kho-doan"
```

## 4. Deploy public lên Render.com (free tier)

1. Đẩy project này lên một repo GitHub (public hoặc private đều được).
2. Vào https://render.com → đăng nhập bằng GitHub.
3. **New +** → **Web Service** → chọn repo vừa đẩy lên.
4. Cấu hình:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Environment Variable:** thêm `SECRET_KEY` = chuỗi bí mật của bạn
5. Bấm **Create Web Service** → đợi vài phút build xong sẽ có link dạng
   `https://ten-app.onrender.com` để chia sẻ công khai.

### ⚠️ Lưu ý quan trọng về tài nguyên

- Gói free của Render chỉ có ~512MB RAM. `tensorflow-cpu` (đã dùng thay vì
  `tensorflow` đầy đủ) nhẹ hơn nhưng vẫn có thể sát giới hạn — nếu app bị
  crash lúc load model, cân nhắc nâng gói trả phí thấp nhất, hoặc dùng
  Railway.app / Fly.io (cũng có free tier, thường rộng RAM hơn).
- File ảnh upload lưu trực tiếp trên ổ đĩa của server. Với gói free, ổ đĩa
  này **không cố định lâu dài** (ephemeral) — mỗi lần deploy lại có thể mất
  ảnh cũ. Nếu cần lưu vĩnh viễn, nên chuyển sang lưu trên dịch vụ như
  Cloudinary hoặc AWS S3 (nằm ngoài phạm vi bản demo này).
- Database đang dùng SQLite (1 file `app.db`) — cũng bị ảnh hưởng bởi ổ đĩa
  ephemeral tương tự. Dùng ổn cho mục đích demo/bảo vệ đồ án; nếu muốn dữ
  liệu bền vững, đổi `DATABASE_URL` sang PostgreSQL free tier của Render.

## 5. Cấu trúc project

```
pneumonia_webapp/
├── app.py                 # Toàn bộ logic Flask (routes, auth, model AI)
├── requirements.txt
├── Procfile                # Lệnh khởi động cho Render/Railway
├── model/
│   └── pneumonia_model.keras   # Bạn tự copy vào đây
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html      # Trang User: upload + lịch sử của mình
│   └── admin.html          # Trang Admin: thống kê + toàn bộ user/scan
├── static/
│   └── style.css
└── uploads/                 # Ảnh X-quang được lưu ở đây
```
