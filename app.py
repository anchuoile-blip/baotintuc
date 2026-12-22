
import os, re, sqlite3, unicodedata, uuid
from datetime import datetime, timedelta 
from functools import wraps
from urllib.parse import urlencode
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, request, redirect, url_for, session, flash, jsonify, abort, render_template
from jinja2 import DictLoader

app = Flask(__name__)
app.secret_key = "bao-viet-secret-key-2025"

# Fly.io không cho ghi vào thư mục code, phải dùng /tmp
UPLOAD_DIR = "/data/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)
DB = "/data/database.db"
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp", "gif"}

# ========================= DATABASE =========================
def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def slugify(text):
    text = unicodedata.normalize("NFD", str(text or ""))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.replace("đ", "d").replace("Đ", "D")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "bai-viet"

def unique_slug(conn, table, base_slug, current_id=None):
    slug = base_slug
    i = 2
    while True:
        if current_id:
            row = conn.execute(f"SELECT id FROM {table} WHERE slug=? AND id!=?", (slug, current_id)).fetchone()
        else:
            row = conn.execute(f"SELECT id FROM {table} WHERE slug=?", (slug,)).fetchone()
        if not row:
            return slug
        slug = f"{base_slug}-{i}"
        i += 1

def init_db():
    conn = db()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        fullname TEXT,
        role TEXT DEFAULT 'author',
        active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS categories(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        slug TEXT UNIQUE NOT NULL,
        description TEXT
    );
    CREATE TABLE IF NOT EXISTS articles(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        slug TEXT UNIQUE NOT NULL,
        category_id INTEGER,
        author_id INTEGER,
        cover TEXT,
        summary TEXT,
        content TEXT,
        tags TEXT,
        meta_desc TEXT,
        status TEXT DEFAULT 'draft',
        views INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        published_at TEXT
    );
    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE TABLE IF NOT EXISTS contacts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, email TEXT, message TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS logs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        action TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)

    defaults = {
        "site_name": "BÁO VIỆT",
        "slogan": "Tin tức nhanh — Góc nhìn sâu",
        "description": "Báo điện tử cập nhật tin tức thời sự, công nghệ, kinh tế, văn hóa và thể thao.",
        "contact_email": "toasoan@baoviet.vn",
        "contact_phone": "024 1234 5678",
        "address": "123 Phố Báo Chí, Hà Nội",
        "facebook": "#",
        "youtube": "#",
    }
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))

    if not c.execute("SELECT id FROM users WHERE username='admin'").fetchone():
        users_seed = [
            ("admin", "admin123", "Quản trị viên", "admin"),
            ("editor", "editor123", "Biên tập viên", "editor"),
            ("author", "author123", "Phóng viên Minh Anh", "author"),
        ]
        for u, p, fn, r in users_seed:
            c.execute("INSERT INTO users(username,password,fullname,role) VALUES(?,?,?,?)",
                      (u, generate_password_hash(p), fn, r))

    if not c.execute("SELECT id FROM categories").fetchone():
        cats = [
            ("Thời sự", "thoi-su", "Tin tức thời sự trong nước và quốc tế"),
            ("Công nghệ", "cong-nghe", "Công nghệ, AI, thiết bị và xu hướng số"),
            ("Kinh tế", "kinh-te", "Thị trường, tài chính, doanh nghiệp"),
            ("Văn hóa", "van-hoa", "Văn hóa, nghệ thuật, đời sống"),
            ("Thể thao", "the-thao", "Thể thao trong nước và quốc tế"),
        ]
        c.executemany("INSERT INTO categories(name,slug,description) VALUES(?,?,?)", cats)

    if not c.execute("SELECT id FROM articles").fetchone():
        cat_rows = {r["slug"]: r["id"] for r in c.execute("SELECT id,slug FROM categories").fetchall()}
        author_id = c.execute("SELECT id FROM users WHERE username='author'").fetchone()["id"]
        now = datetime.now()
        p1 = (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        p2 = (now - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S")
        p3 = (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        p4 = (now - timedelta(days=1, hours=4)).strftime("%Y-%m-%d %H:%M:%S")
        p5 = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
        p6 = (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
        p7 = (now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S")

        articles_seed = [
            (
                "Hà Nội công bố quy hoạch đô thị thông minh giai đoạn mới",
                "ha-noi-cong-bo-quy-hoach-do-thi-thong-minh",
                cat_rows["thoi-su"],
                "https://images.unsplash.com/photo-1504711434969-e33886168f5c?auto=format&fit=crop&w=1200&q=80",
                "Quy hoạch tập trung vào giao thông xanh, hạ tầng số và không gian công cộng hiện đại cho người dân.",
                "<p>Thành phố Hà Nội vừa công bố khung quy hoạch đô thị thông minh giai đoạn mới, hướng tới mục tiêu đồng bộ hạ tầng số và nâng cao chất lượng sống của người dân.</p><h2>Trọng tâm giao thông xanh</h2><p>Theo kế hoạch, hệ thống giao thông công cộng sẽ được kết nối với dữ liệu thời gian thực, giúp người dân theo dõi lộ trình và giảm ùn tắc giờ cao điểm.</p><blockquote>Chuyển đổi số không chỉ là công nghệ, mà là cách phục vụ người dân tốt hơn mỗi ngày.</blockquote><p>Các khu vực trung tâm sẽ ưu tiên không gian đi bộ, cây xanh và trạm dịch vụ công trực tuyến.</p><ul><li>Nâng cấp hệ thống camera giao thông thông minh</li><li>Mở rộng dịch vụ công trực tuyến mức độ 4</li><li>Phát triển mạng lưới xe buýt điện</li></ul>",
                "Hà Nội, quy hoạch, đô thị thông minh, giao thông",
                "Quy hoạch đô thị thông minh Hà Nội giai đoạn mới với trọng tâm giao thông xanh và hạ tầng số.",
                "published", 1280, p1, p1
            ),
            (
                "Trí tuệ nhân tạo tạo sinh bước vào kỷ nguyên ứng dụng thực tế",
                "tri-tue-nhan-tao-tao-sinh-ung-dung-thuc-te",
                cat_rows["cong-nghe"],
                "https://images.unsplash.com/photo-1677442136019-21780ecad995?auto=format&fit=crop&w=1200&q=80",
                "Các doanh nghiệp Việt đẩy mạnh ứng dụng AI vào chăm sóc khách hàng, sản xuất và phân tích dữ liệu.",
                "<p>Trí tuệ nhân tạo tạo sinh đang chuyển từ giai đoạn thử nghiệm sang ứng dụng thực tế trong nhiều ngành nghề tại Việt Nam.</p><h2>Từ trợ lý ảo đến tự động hóa</h2><p>Nhiều doanh nghiệp đã triển khai trợ lý ảo xử lý yêu cầu khách hàng, đồng thời dùng AI để phân tích dữ liệu vận hành.</p><blockquote>Công nghệ chỉ có giá trị khi giải quyết được bài toán thực tế của con người.</blockquote><p>Chuyên gia khuyến nghị doanh nghiệp cần chuẩn hóa dữ liệu và đào tạo nhân sự trước khi mở rộng quy mô ứng dụng.</p>",
                "AI, trí tuệ nhân tạo, công nghệ, chuyển đổi số",
                "Ứng dụng trí tuệ nhân tạo tạo sinh trong doanh nghiệp Việt Nam.",
                "published", 965, p2, p2
            ),
            (
                "Thị trường bán lẻ trực tuyến tăng trưởng mạnh dịp cuối năm",
                "thi-truong-ban-le-truc-tuyen-tang-truong",
                cat_rows["kinh-te"],
                "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=1200&q=80",
                "Người tiêu dùng chuyển mạnh sang mua sắm trực tuyến, thúc đẩy logistics và thanh toán số phát triển.",
                "<p>Thị trường bán lẻ trực tuyến ghi nhận mức tăng trưởng tích cực trong những tháng cuối năm nhờ nhu cầu mua sắm tăng cao.</p><h2>Thanh toán số lên ngôi</h2><p>Tỷ lệ giao dịch không tiền mặt tiếp tục tăng, đặc biệt ở nhóm người tiêu dùng trẻ tại các đô thị lớn.</p><p>Các doanh nghiệp bán lẻ đẩy mạnh đầu tư vào trải nghiệm mua sắm đa kênh và giao hàng nhanh.</p>",
                "kinh tế, bán lẻ, thương mại điện tử",
                "Bán lẻ trực tuyến tăng trưởng mạnh dịp cuối năm.",
                "published", 742, p3, p3
            ),
            (
                "Triển lãm nghệ thuật đương đại tôn vinh văn hóa truyền thống",
                "trien-lam-nghe-thuat-duong-dai-van-hoa-truyen-thong",
                cat_rows["van-hoa"],
                "https://images.unsplash.com/photo-1513364776144-60967b0f800f?auto=format&fit=crop&w=1200&q=80",
                "Những tác phẩm kết hợp chất liệu truyền thống và ngôn ngữ thị giác hiện đại thu hút đông đảo người xem.",
                "<p>Triển lãm nghệ thuật đương đại đang diễn ra tại trung tâm thành phố, quy tụ nhiều nghệ sĩ trẻ và các tác phẩm sắp đặt ấn tượng.</p><h2>Giao thoa truyền thống và hiện đại</h2><p>Điểm nhấn của triển lãm là sự kết hợp giữa lụa, gốm và các chất liệu tái chế trong không gian trưng bày mở.</p><blockquote>Văn hóa truyền thống luôn có thể kể câu chuyện mới bằng ngôn ngữ đương đại.</blockquote>",
                "văn hóa, nghệ thuật, triển lãm",
                "Triển lãm nghệ thuật đương đại tôn vinh văn hóa truyền thống.",
                "published", 530, p4, p4
            ),
            (
                "Đội tuyển bóng đá quốc gia tích cực chuẩn bị cho giải đấu khu vực",
                "doi-tuyen-bong-da-quoc-gia-chuan-bi-giai-dau",
                cat_rows["the-thao"],
                "https://images.unsplash.com/photo-1461896836934-ffe607ba8211?auto=format&fit=crop&w=1200&q=80",
                "Ban huấn luyện tập trung vào thể lực, chiến thuật và sự gắn kết của đội hình trẻ.",
                "<p>Đội tuyển quốc gia đang bước vào giai đoạn tập huấn cuối cùng trước khi bước vào giải đấu khu vực.</p><h2>Chiến thuật linh hoạt</h2><p>Ban huấn luyện cho biết sẽ linh hoạt thay đổi sơ đồ tùy đối thủ, đồng thời trao cơ hội cho các cầu thủ trẻ.</p><p>Người hâm mộ kỳ vọng đội tuyển sẽ có màn trình diễn thuyết phục và tiến sâu tại giải đấu năm nay.</p>",
                "thể thao, bóng đá, đội tuyển",
                "Đội tuyển bóng đá quốc gia chuẩn bị cho giải đấu khu vực.",
                "published", 1104, p5, p5
            ),
            (
                "Nghiên cứu mới: năng lượng tái tạo chiếm tỷ trọng lớn trong lưới điện",
                "nghien-cuu-nang-luong-tai-tao-luoi-dien",
                cat_rows["cong-nghe"],
                "https://images.unsplash.com/photo-1509391366360-2e959784a276?auto=format&fit=crop&w=1200&q=80",
                "Điện mặt trời và điện gió tiếp tục được mở rộng, kèm hệ thống lưu trữ thông minh.",
                "<p>Các nghiên cứu gần đây cho thấy tỷ trọng năng lượng tái tạo trong hệ thống điện ngày càng tăng.</p><h2>Lưu trữ là chìa khóa</h2><p>Hệ thống pin lưu trữ giúp cân bằng phụ tải và nâng cao độ ổn định của lưới điện.</p><p>Doanh nghiệp và hộ gia đình đang quan tâm hơn đến giải pháp điện mặt trời áp mái.</p>",
                "năng lượng, công nghệ, môi trường",
                "Năng lượng tái tạo chiếm tỷ trọng lớn trong lưới điện.",
                "published", 618, p6, p6
            ),
            (
                "Kinh tế số mở ra cơ hội mới cho doanh nghiệp nhỏ và vừa",
                "kinh-te-so-co-hoi-doanh-nghiep-nho-va-vua",
                cat_rows["kinh-te"],
                "https://images.unsplash.com/photo-1556761175-b413da4baf72?auto=format&fit=crop&w=1200&q=80",
                "Các nền tảng số giúp doanh nghiệp nhỏ tiếp cận khách hàng và tối ưu vận hành hiệu quả hơn.",
                "<p>Chuyển đổi số đang tạo ra nhiều cơ hội cho doanh nghiệp nhỏ và vừa trong việc mở rộng thị trường.</p><h2>Bán hàng đa kênh</h2><p>Doanh nghiệp có thể kết hợp cửa hàng truyền thống với sàn thương mại điện tử và mạng xã hội để tăng doanh thu.</p><p>Việc quản lý dữ liệu khách hàng tốt giúp cá nhân hóa trải nghiệm và giữ chân khách hàng lâu dài.</p>",
                "kinh tế số, doanh nghiệp, SME",
                "Kinh tế số mở ra cơ hội cho doanh nghiệp nhỏ và vừa.",
                "published", 489, p7, p7
            ),
        ]

        for (title, slug, cat_id, cover, summary, content, tags, meta, status, views, created, pub) in articles_seed:
            c.execute("""INSERT INTO articles
                (title, slug, category_id, author_id, cover, summary, content, tags, meta_desc, status, views, created_at, updated_at, published_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (title, slug, cat_id, author_id, cover, summary, content, tags, meta, status, views, created, pub, pub))

        c.execute("""INSERT INTO articles
            (title, slug, category_id, author_id, cover, summary, content, tags, meta_desc, status, views, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("Bản nháp: Xu hướng làm việc từ xa trong năm tới",
             "ban-nhap-xu-huong-lam-viec-tu-xa",
             cat_rows["thoi-su"], author_id,
             "https://images.unsplash.com/photo-1521737604893-d14cc237f11d?auto=format&fit=crop&w=1200&q=80",
             "Tóm tắt bản nháp về xu hướng làm việc linh hoạt.",
             "<p>Nội dung bản nháp đang chờ biên tập viên duyệt...</p>",
             "làm việc từ xa, xu hướng",
             "Bản nháp xu hướng làm việc từ xa.",
             "pending", 0,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    if not c.execute("SELECT id FROM contacts").fetchone():
        c.execute("INSERT INTO contacts(name,email,message) VALUES(?,?,?)",
                  ("Nguyễn Văn A", "vana@example.com", "Tôi muốn gửi tin bài cộng tác cho tòa soạn."))
    if not c.execute("SELECT id FROM logs").fetchone():
        c.execute("INSERT INTO logs(username,action) VALUES(?,?)",
                  ("system", "Khởi tạo dữ liệu mẫu website"))

    conn.commit()
    conn.close()

# GỌI INIT NGAY KHI IMPORT (để Gunicorn trên Fly.io cũng tạo bảng)
init_db()

# ========================= HELPERS =========================
def get_settings():
    conn = db()
    rows = conn.execute("SELECT key,value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}

def get_categories():
    conn = db()
    rows = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    conn.close()
    return rows

def get_current_user():
    uid = session.get("uid")
    if not uid:
        return None
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
    conn.close()
    return u

def add_log(action):
    u = get_current_user()
    username = u["username"] if u else "system"
    conn = db()
    conn.execute("INSERT INTO logs(username,action) VALUES(?,?)", (username, action))
    conn.commit()
    conn.close()

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not get_current_user():
            flash("Vui lòng đăng nhập để tiếp tục.", "error")
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return wrapper

def roles_required(*roles):
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            u = get_current_user()
            if not u:
                return redirect(url_for("admin_login"))
            if u["role"] not in roles:
                flash("Bạn không có quyền truy cập chức năng này.", "error")
                return redirect(url_for("admin_dashboard"))
            return f(*args, **kwargs)
        return wrapper
    return deco

def can_edit_article(u, art):
    return u["role"] in ("admin", "editor") or art["author_id"] == u["id"]

def save_upload(file):
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXT:
        return None
    filename = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(UPLOAD_DIR, filename)
    file.save(path)
    return "/uploads/" + filename

def get_article_by_slug(slug):
    conn = db()
    art = conn.execute("""SELECT a.*, c.name AS category_name, c.slug AS category_slug,
                                 u.fullname AS author_name, u.username AS author_username
                          FROM articles a
                          LEFT JOIN categories c ON a.category_id=c.id
                          LEFT JOIN users u ON a.author_id=u.id
                          WHERE a.slug=?""", (slug,)).fetchone()
    conn.close()
    return art

def query_articles(where="a.status='published'", params=(), order="a.published_at DESC", limit=None, offset=0):
    sql = f"""SELECT a.*, c.name AS category_name, c.slug AS category_slug,
                     u.fullname AS author_name, u.username AS author_username
              FROM articles a
              LEFT JOIN categories c ON a.category_id=c.id
              LEFT JOIN users u ON a.author_id=u.id
              WHERE {where} ORDER BY {order}"""
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        params = tuple(params) + (limit, offset)
    conn = db()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return rows

def count_articles(where="a.status='published'", params=()):
    conn = db()
    row = conn.execute(f"SELECT COUNT(*) c FROM articles a WHERE {where}", tuple(params)).fetchone()
    conn.close()
    return row["c"]

def get_sidebar_data():
    latest_sidebar = query_articles(limit=5)
    most_viewed = query_articles(order="a.views DESC", limit=5)
    all_pub = query_articles(order="a.published_at DESC")
    tag_cloud = {}
    for a in all_pub:
        for t in (a["tags"] or "").split(","):
            t = t.strip()
            if t:
                tag_cloud[t] = tag_cloud.get(t, 0) + 1
    tags_sorted = sorted(tag_cloud.items(), key=lambda x: -x[1])[:14]
    return dict(latest_sidebar=latest_sidebar, most_viewed=most_viewed, tags_sorted=tags_sorted)

@app.template_filter("read_time")
def read_time_filter(html):
    text = re.sub(r"<[^>]+>", " ", html or "")
    words = len(text.split())
    return max(1, round(words / 200))

@app.template_filter("dt")
def dt_filter(val, fmt="%d/%m/%Y %H:%M"):
    if not val:
        return ""
    s = str(val)[:19]
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s[:len(f)], f).strftime(fmt)
        except ValueError:
            pass
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime(fmt)
    except Exception:
        return str(val)

@app.context_processor
def inject_globals():
    def page_url(n):
        args = request.args.to_dict()
        args["page"] = n
        return request.path + "?" + urlencode(args)
    return dict(
        settings=get_settings(),
        nav_categories=get_categories(),
        current_user=get_current_user(),
        page_url=page_url,
        now=datetime.now(),
    )

# ========================= ROUTE PHỤC VỤ ẢNH UPLOAD =========================
@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    from flask import send_from_directory
    return send_from_directory(UPLOAD_DIR, filename)

# ========================= TEMPLATES =========================
TEMPLATES = {}

TEMPLATES["public_base.html"] = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{% block title %}{{ settings.site_name }}{% endblock %}</title>
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,500;0,600;0,700;0,800;1,600&family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root { --red:#C0292B; --ink:#141414; --cream:#FAF9F6; --paper:#FFFFFF; }
  body { font-family:'Be Vietnam Pro', sans-serif; background:var(--cream); color:var(--ink); }
  .font-serif { font-family:'Playfair Display', serif; }
  .line-clamp-2 { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  .line-clamp-3 { display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
  .article-body p { margin-bottom:1.1rem; line-height:1.85; color:#262626; font-size:17px; }
  .article-body h2 { font-family:'Playfair Display', serif; font-size:27px; font-weight:700; margin:30px 0 12px; color:#111; line-height:1.3; }
  .article-body h3 { font-size:21px; font-weight:700; margin:22px 0 10px; }
  .article-body blockquote { border-left:4px solid var(--red); padding:12px 20px; margin:20px 0; background:#F2EEE4; font-style:italic; font-size:18px; color:#333; }
  .article-body img { max-width:100%; border-radius:6px; margin:18px auto; display:block; }
  .article-body ul, .article-body ol { margin:12px 0 18px 24px; line-height:1.8; }
  .article-body li { margin-bottom:6px; }
  .article-body a { color:var(--red); text-decoration:underline; }
  .masthead-rule { border-top:3px solid var(--ink); border-bottom:1px solid #D6D0C4; }
</style>
</head>
<body class="min-h-screen flex flex-col">
  <div class="bg-[#141414] text-stone-300 text-xs">
    <div class="max-w-6xl mx-auto px-4 py-2 flex items-center justify-between gap-4">
      <span>{{ now.strftime('%d/%m/%Y') }}</span>
      <span class="hidden sm:inline text-stone-400">{{ settings.slogan }}</span>
      <div class="flex items-center gap-4">
        <a href="{{ url_for('about') }}" class="hover:text-white transition">Giới thiệu</a>
        <a href="{{ url_for('contact') }}" class="hover:text-white transition">Liên hệ</a>
        {% if current_user %}
          <a href="{{ url_for('admin_dashboard') }}" class="text-red-400 font-semibold hover:text-white transition">Vào quản trị</a>
        {% else %}
          <a href="{{ url_for('admin_login') }}" class="text-stone-400 hover:text-white transition">Tòa soạn</a>
        {% endif %}
      </div>
    </div>
  </div>

  <header class="bg-[#FAF9F6] masthead-rule">
    <div class="max-w-6xl mx-auto px-4 py-5 flex flex-col md:flex-row items-center justify-between gap-4">
      <div class="flex items-center gap-2.5 text-center md:text-left">
  <svg width="42" height="42" viewBox="0 0 48 48" fill="none">
    <rect x="2" y="2" width="44" height="44" rx="8" fill="#C0292B"/>
    <path d="M14 14h20v4H14zM14 22h14v4H14zM14 30h20v4H14z" fill="#fff"/>
  </svg>
  <div>
    <a href="{{ url_for('index') }}" class="font-serif text-4xl md:text-5xl font-extrabold tracking-tight text-[#141414] leading-none block">{{ settings.site_name }}</a>
    <p class="text-xs text-stone-500 mt-1 tracking-wide">{{ settings.slogan }}</p>
  </div>
</div>
      <form action="{{ url_for('search') }}" method="GET" class="flex w-full md:w-72">
        <input type="text" name="q" value="{{ request.args.get('q','') }}" placeholder="Tìm kiếm tin tức..."
               class="w-full px-3.5 py-2 border border-stone-300 rounded-l bg-white text-sm focus:outline-none focus:border-[#C0292B]">
        <button class="bg-[#C0292B] text-white px-4 py-2 rounded-r text-sm font-semibold hover:bg-[#a81f21] transition">Tìm</button>
      </form>
    </div>
    <nav class="border-t border-stone-200 bg-white">
      <div class="max-w-6xl mx-auto px-4 flex items-center gap-1 overflow-x-auto text-sm font-semibold uppercase tracking-wide">
        <a href="{{ url_for('index') }}" class="px-3 py-2.5 whitespace-nowrap hover:text-[#C0292B] transition {% if request.endpoint=='index' %}text-[#C0292B] border-b-2 border-[#C0292B]{% endif %}">Trang chủ</a>
        {% for c in nav_categories %}
          <a href="{{ url_for('category', slug=c.slug) }}" class="px-3 py-2.5 whitespace-nowrap hover:text-[#C0292B] transition {% if request.endpoint=='category' and request.view_args.get('slug')==c.slug %}text-[#C0292B] border-b-2 border-[#C0292B]{% endif %}">{{ c.name }}</a>
        {% endfor %}
      </div>
    </nav>
  </header>

  {% with msgs = get_flashed_messages(with_categories=true) %}
    {% if msgs %}
      <div class="max-w-6xl mx-auto px-4 pt-4 w-full">
        {% for cat, msg in msgs %}
          <div class="mb-2 px-4 py-2.5 rounded text-sm border {{ 'bg-emerald-50 text-emerald-800 border-emerald-200' if cat=='success' else 'bg-red-50 text-red-800 border-red-200' }}">{{ msg }}</div>
        {% endfor %}
      </div>
    {% endif %}
  {% endwith %}

  <main class="flex-1 max-w-6xl mx-auto px-4 py-6 w-full">
    {% block content %}{% endblock %}
  </main>

  <footer class="bg-[#141414] text-stone-400 mt-10">
    <div class="max-w-6xl mx-auto px-4 py-10 grid md:grid-cols-3 gap-8 text-sm">
      <div>
        <p class="font-serif text-2xl font-bold text-white mb-2">{{ settings.site_name }}</p>
        <p class="text-stone-400 leading-relaxed">{{ settings.description }}</p>
      </div>
      <div>
        <p class="text-white font-semibold mb-3">Chuyên mục</p>
        <div class="grid grid-cols-2 gap-1.5">
          {% for c in nav_categories %}
            <a href="{{ url_for('category', slug=c.slug) }}" class="hover:text-white transition">{{ c.name }}</a>
          {% endfor %}
        </div>
      </div>
      <div>
        <p class="text-white font-semibold mb-3">Tòa soạn</p>
        <p>Địa chỉ: {{ settings.address }}</p>
        <p>Điện thoại: {{ settings.contact_phone }}</p>
        <p>Email: {{ settings.contact_email }}</p>
        <div class="flex gap-4 mt-3">
          <a href="{{ settings.facebook }}" class="hover:text-white transition">Facebook</a>
          <a href="{{ settings.youtube }}" class="hover:text-white transition">YouTube</a>
        </div>
      </div>
    </div>
    <div class="border-t border-stone-800 py-4 text-center text-xs text-stone-500">
      © {{ now.year }} {{ settings.site_name }}. Bản demo website tin tức động chạy Flask + SQLite.
    </div>
  </footer>
</body>
</html>"""

TEMPLATES["_sidebar.html"] = """
<aside class="space-y-6">
  <div class="bg-white border border-stone-200 rounded-lg p-4">
    <h3 class="font-serif text-lg font-bold border-l-4 border-[#C0292B] pl-2.5 mb-3">Tin mới nhất</h3>
    <div class="space-y-3">
      {% for a in latest_sidebar %}
      <a href="{{ url_for('article', slug=a.slug) }}" class="flex gap-3 group">
        <img src="{{ a.cover }}" class="w-20 h-14 object-cover rounded shrink-0 bg-stone-200" alt="">
        <div>
          <p class="text-sm font-semibold leading-snug line-clamp-2 group-hover:text-[#C0292B] transition">{{ a.title }}</p>
          <p class="text-[11px] text-stone-400 mt-1">{{ a.published_at|dt('%d/%m/%Y') }}</p>
        </div>
      </a>
      {% endfor %}
    </div>
  </div>

  <div class="bg-white border border-stone-200 rounded-lg p-4">
    <h3 class="font-serif text-lg font-bold border-l-4 border-[#C0292B] pl-2.5 mb-3">Xem nhiều</h3>
    <ol class="space-y-3">
      {% for a in most_viewed %}
      <li>
        <a href="{{ url_for('article', slug=a.slug) }}" class="flex items-start gap-2.5 group">
          <span class="font-serif text-xl font-bold text-[#C0292B] leading-none mt-0.5">{{ loop.index }}</span>
          <div>
            <p class="text-sm font-medium leading-snug line-clamp-2 group-hover:text-[#C0292B] transition">{{ a.title }}</p>
            <p class="text-[11px] text-stone-400 mt-0.5">{{ a.views }} lượt xem</p>
          </div>
        </a>
      </li>
      {% endfor %}
    </ol>
  </div>

  <div class="bg-white border border-stone-200 rounded-lg p-4">
    <h3 class="font-serif text-lg font-bold border-l-4 border-[#C0292B] pl-2.5 mb-3">Từ khóa</h3>
    <div class="flex flex-wrap gap-2">
      {% for tag, cnt in tags_sorted %}
        <a href="{{ url_for('search', q=tag) }}" class="text-xs px-2.5 py-1 bg-stone-100 hover:bg-[#C0292B] hover:text-white rounded transition">#{{ tag }}</a>
      {% endfor %}
    </div>
  </div>
</aside>
"""

TEMPLATES["home.html"] = """{% extends "public_base.html" %}
{% block content %}
{% if featured %}
<section class="grid md:grid-cols-3 gap-5 mb-10">
  {% set main = featured[0] %}
  <a href="{{ url_for('article', slug=main.slug) }}" class="md:col-span-2 relative rounded-xl overflow-hidden group block h-[340px] md:h-[430px] bg-zinc-900 shadow-sm">
    <img src="{{ main.cover }}" class="w-full h-full object-cover group-hover:scale-105 transition duration-700" alt="">
    <div class="absolute inset-0 bg-gradient-to-t from-black/90 via-black/40 to-transparent"></div>
    <div class="absolute bottom-0 p-5 md:p-8 text-white">
      <span class="inline-block bg-[#C0292B] text-white text-xs font-bold px-2.5 py-1 rounded uppercase tracking-wider">{{ main.category_name }}</span>
      <h2 class="font-serif text-2xl md:text-4xl font-bold mt-3 leading-snug">{{ main.title }}</h2>
      <p class="text-gray-200 text-sm mt-2 line-clamp-2 max-w-2xl">{{ main.summary }}</p>
      <p class="text-xs text-gray-300 mt-3">{{ main.author_name }} • {{ main.published_at|dt('%d/%m/%Y') }} • {{ main.content|read_time }} phút đọc</p>
    </div>
  </a>
  <div class="flex flex-col gap-5">
    {% for a in featured[1:3] %}
    <a href="{{ url_for('article', slug=a.slug) }}" class="relative rounded-xl overflow-hidden group block flex-1 min-h-[190px] bg-zinc-900 shadow-sm">
      <img src="{{ a.cover }}" class="w-full h-full object-cover group-hover:scale-105 transition duration-700" alt="">
      <div class="absolute inset-0 bg-gradient-to-t from-black/90 via-black/30 to-transparent"></div>
      <div class="absolute bottom-0 p-4 text-white">
        <span class="text-[11px] font-bold uppercase tracking-wider text-red-400">{{ a.category_name }}</span>
        <h3 class="font-serif text-lg font-bold leading-snug mt-1 line-clamp-2">{{ a.title }}</h3>
        <p class="text-[11px] text-gray-300 mt-1">{{ a.published_at|dt('%d/%m/%Y') }} • {{ a.views }} xem</p>
      </div>
    </a>
    {% endfor %}
  </div>
</section>
{% endif %}

<div class="grid lg:grid-cols-3 gap-8">
  <div class="lg:col-span-2">
    <div class="flex items-center justify-between mb-5 border-b border-stone-200 pb-2">
      <h2 class="font-serif text-2xl font-bold">Tin mới cập nhật</h2>
      <span class="text-xs text-stone-500">Tổng {{ total_latest }} bài viết</span>
    </div>

    {% if latest %}
    <div class="grid sm:grid-cols-2 gap-6">
      {% for a in latest %}
      <article class="bg-white border border-stone-200 rounded-lg overflow-hidden hover:shadow-md transition flex flex-col">
        <a href="{{ url_for('article', slug=a.slug) }}" class="block aspect-[16/10] overflow-hidden bg-stone-100">
          <img src="{{ a.cover }}" class="w-full h-full object-cover hover:scale-105 transition duration-500" alt="">
        </a>
        <div class="p-4 flex-1 flex flex-col">
          <a href="{{ url_for('category', slug=a.category_slug) }}" class="text-[11px] font-bold uppercase tracking-wider text-[#C0292B]">{{ a.category_name }}</a>
          <a href="{{ url_for('article', slug=a.slug) }}" class="font-serif text-lg font-bold text-zinc-900 mt-1 leading-snug hover:text-[#C0292B] transition line-clamp-2">{{ a.title }}</a>
          <p class="text-sm text-zinc-600 mt-2 line-clamp-2">{{ a.summary }}</p>
          <div class="mt-auto pt-3 text-xs text-zinc-400 flex justify-between">
            <span>{{ a.author_name }}</span>
            <span>{{ a.published_at|dt('%d/%m/%Y') }} • {{ a.views }} xem</span>
          </div>
        </div>
      </article>
      {% endfor %}
    </div>

    {% if total_pages > 1 %}
    <div class="flex justify-center items-center gap-2 mt-8">
      {% if page > 1 %}<a href="{{ page_url(page-1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm hover:bg-white">← Trước</a>{% endif %}
      <span class="text-sm text-stone-500">Trang {{ page }} / {{ total_pages }}</span>
      {% if page < total_pages %}<a href="{{ page_url(page+1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm hover:bg-white">Sau →</a>{% endif %}
    </div>
    {% endif %}
    {% else %}
    <p class="text-stone-500 py-10 text-center">Chưa có bài viết nào.</p>
    {% endif %}
  </div>

  {{ sidebar|safe }}
</div>
{% endblock %}
"""

TEMPLATES["category.html"] = """{% extends "public_base.html" %}
{% block title %}{{ category.name }} — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="border-b-2 border-[#141414] pb-4 mb-6">
  <p class="text-xs uppercase tracking-widest text-[#C0292B] font-bold">Chuyên mục</p>
  <h1 class="font-serif text-3xl md:text-4xl font-bold mt-1">{{ category.name }}</h1>
  {% if category.description %}<p class="text-stone-600 mt-2">{{ category.description }}</p>{% endif %}
</div>

<div class="grid lg:grid-cols-3 gap-8">
  <div class="lg:col-span-2">
    {% if articles %}
    <div class="grid sm:grid-cols-2 gap-6">
      {% for a in articles %}
      <article class="bg-white border border-stone-200 rounded-lg overflow-hidden hover:shadow-md transition flex flex-col">
        <a href="{{ url_for('article', slug=a.slug) }}" class="block aspect-[16/10] overflow-hidden bg-stone-100">
          <img src="{{ a.cover }}" class="w-full h-full object-cover hover:scale-105 transition duration-500" alt="">
        </a>
        <div class="p-4 flex-1 flex flex-col">
          <span class="text-[11px] font-bold uppercase tracking-wider text-[#C0292B]">{{ a.category_name }}</span>
          <a href="{{ url_for('article', slug=a.slug) }}" class="font-serif text-lg font-bold mt-1 leading-snug hover:text-[#C0292B] transition line-clamp-2">{{ a.title }}</a>
          <p class="text-sm text-zinc-600 mt-2 line-clamp-2">{{ a.summary }}</p>
          <div class="mt-auto pt-3 text-xs text-zinc-400 flex justify-between">
            <span>{{ a.author_name }}</span><span>{{ a.published_at|dt('%d/%m/%Y') }}</span>
          </div>
        </div>
      </article>
      {% endfor %}
    </div>
    {% if total_pages > 1 %}
    <div class="flex justify-center items-center gap-2 mt-8">
      {% if page > 1 %}<a href="{{ page_url(page-1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">← Trước</a>{% endif %}
      <span class="text-sm text-stone-500">Trang {{ page }} / {{ total_pages }}</span>
      {% if page < total_pages %}<a href="{{ page_url(page+1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">Sau →</a>{% endif %}
    </div>
    {% endif %}
    {% else %}
    <p class="text-stone-500 py-10 text-center">Chuyên mục này chưa có bài viết.</p>
    {% endif %}
  </div>
  {{ sidebar|safe }}
</div>
{% endblock %}
"""

TEMPLATES["article.html"] = """{% extends "public_base.html" %}
{% block title %}{{ article.title }} — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="grid lg:grid-cols-3 gap-8">
  <article class="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5 md:p-8">
    <nav class="text-xs text-stone-500 mb-3 flex items-center gap-1.5 flex-wrap">
      <a href="{{ url_for('index') }}" class="hover:text-[#C0292B]">Trang chủ</a>
      <span>/</span>
      <a href="{{ url_for('category', slug=article.category_slug) }}" class="hover:text-[#C0292B] font-semibold text-[#C0292B]">{{ article.category_name }}</a>
    </nav>

    {% if article.status != 'published' %}
      <div class="mb-4 px-3 py-2 bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded">
        Đang xem trước bài ở trạng thái: <b>{{ article.status }}</b>
      </div>
    {% endif %}

    <h1 class="font-serif text-3xl md:text-4xl font-extrabold leading-tight text-zinc-900">{{ article.title }}</h1>
    <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-stone-500 mt-4 pb-4 border-b border-stone-200">
      <span>Tác giả: <a href="{{ url_for('author', username=article.author_username) }}" class="font-semibold text-zinc-800 hover:text-[#C0292B]">{{ article.author_name or article.author_username }}</a></span>
      <span>•</span>
      <span>{{ article.published_at|dt('%d/%m/%Y %H:%M') if article.published_at else article.created_at|dt('%d/%m/%Y') }}</span>
      <span>•</span>
      <span>{{ article.content|read_time }} phút đọc</span>
      <span>•</span>
      <span>{{ article.views }} lượt xem</span>
    </div>

    {% if article.cover %}
    <figure class="my-6">
      <img src="{{ article.cover }}" alt="{{ article.title }}" class="w-full max-h-[480px] object-cover rounded-lg">
      {% if article.summary %}<figcaption class="text-xs text-stone-500 mt-2 italic">{{ article.summary }}</figcaption>{% endif %}
    </figure>
    {% endif %}

    <div class="article-body">
      {{ article.content|safe }}
    </div>

    {% if article.tags %}
    <div class="mt-8 pt-4 border-t border-stone-200 flex flex-wrap gap-2 items-center">
      <span class="text-xs font-bold uppercase text-stone-500">Từ khóa:</span>
      {% for t in article.tags.split(',') %}
        {% if t.strip() %}
        <a href="{{ url_for('search', q=t.strip()) }}" class="text-xs px-2.5 py-1 bg-stone-100 hover:bg-[#C0292B] hover:text-white rounded transition">#{{ t.strip() }}</a>
        {% endif %}
      {% endfor %}
    </div>
    {% endif %}

    <div class="mt-8 p-4 bg-[#F4F1E8] rounded-lg flex items-center gap-4">
      <div class="w-12 h-12 rounded-full bg-[#C0292B] text-white flex items-center justify-center font-serif text-xl font-bold shrink-0">
        {{ (article.author_name or 'B')[0] }}
      </div>
      <div>
        <p class="text-xs uppercase tracking-wider text-stone-500 font-semibold">Tác giả</p>
        <a href="{{ url_for('author', username=article.author_username) }}" class="font-serif text-lg font-bold hover:text-[#C0292B]">{{ article.author_name or article.author_username }}</a>
        <p class="text-xs text-stone-500">Phóng viên / Cộng tác viên {{ settings.site_name }}</p>
      </div>
    </div>
  </article>

  <div>
    {{ sidebar|safe }}
  </div>
</div>

{% if related %}
<section class="mt-10">
  <h2 class="font-serif text-2xl font-bold border-b border-stone-200 pb-2 mb-5">Bài viết liên quan</h2>
  <div class="grid sm:grid-cols-3 gap-5">
    {% for a in related %}
    <a href="{{ url_for('article', slug=a.slug) }}" class="bg-white border border-stone-200 rounded-lg overflow-hidden group block">
      <div class="aspect-[16/10] overflow-hidden bg-stone-100">
        <img src="{{ a.cover }}" class="w-full h-full object-cover group-hover:scale-105 transition duration-500" alt="">
      </div>
      <div class="p-3.5">
        <span class="text-[11px] font-bold uppercase text-[#C0292B]">{{ a.category_name }}</span>
        <h3 class="font-serif text-base font-bold mt-1 leading-snug group-hover:text-[#C0292B] transition line-clamp-2">{{ a.title }}</h3>
        <p class="text-xs text-stone-400 mt-2">{{ a.published_at|dt('%d/%m/%Y') }}</p>
      </div>
    </a>
    {% endfor %}
  </div>
</section>
{% endif %}
{% endblock %}
"""

TEMPLATES["search.html"] = """{% extends "public_base.html" %}
{% block title %}Tìm kiếm: {{ q }} — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="border-b border-stone-300 pb-3 mb-6">
  <h1 class="font-serif text-2xl md:text-3xl font-bold">Kết quả tìm kiếm cho: <span class="text-[#C0292B]">“{{ q }}”</span></h1>
  <p class="text-sm text-stone-500 mt-1">Tìm thấy {{ total }} bài viết</p>
</div>

<div class="grid lg:grid-cols-3 gap-8">
  <div class="lg:col-span-2">
    {% if articles %}
    <div class="space-y-5">
      {% for a in articles %}
      <article class="bg-white border border-stone-200 rounded-lg p-4 flex flex-col sm:flex-row gap-4 hover:shadow-sm transition">
        <a href="{{ url_for('article', slug=a.slug) }}" class="sm:w-52 shrink-0 aspect-[16/10] rounded overflow-hidden bg-stone-100 block">
          <img src="{{ a.cover }}" class="w-full h-full object-cover" alt="">
        </a>
        <div class="flex-1">
          <span class="text-[11px] font-bold uppercase text-[#C0292B]">{{ a.category_name }}</span>
          <a href="{{ url_for('article', slug=a.slug) }}" class="block font-serif text-xl font-bold mt-1 leading-snug hover:text-[#C0292B] transition">{{ a.title }}</a>
          <p class="text-sm text-zinc-600 mt-2 line-clamp-2">{{ a.summary }}</p>
          <p class="text-xs text-stone-400 mt-2">{{ a.author_name }} • {{ a.published_at|dt('%d/%m/%Y') }} • {{ a.views }} xem</p>
        </div>
      </article>
      {% endfor %}
    </div>
    {% if total_pages > 1 %}
    <div class="flex justify-center items-center gap-2 mt-8">
      {% if page > 1 %}<a href="{{ page_url(page-1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">← Trước</a>{% endif %}
      <span class="text-sm text-stone-500">Trang {{ page }} / {{ total_pages }}</span>
      {% if page < total_pages %}<a href="{{ page_url(page+1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">Sau →</a>{% endif %}
    </div>
    {% endif %}
    {% else %}
    <p class="text-stone-500 py-10">Không tìm thấy bài viết phù hợp. Hãy thử từ khóa khác.</p>
    {% endif %}
  </div>
  {{ sidebar|safe }}
</div>
{% endblock %}
"""

TEMPLATES["author.html"] = """{% extends "public_base.html" %}
{% block title %}{{ author.fullname or author.username }} — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="bg-white border border-stone-200 rounded-xl p-6 mb-6 flex items-center gap-5">
  <div class="w-16 h-16 rounded-full bg-[#C0292B] text-white flex items-center justify-center font-serif text-3xl font-bold">
    {{ (author.fullname or author.username)[0] }}
  </div>
  <div>
    <p class="text-xs uppercase tracking-widest text-stone-500 font-semibold">Tác giả</p>
    <h1 class="font-serif text-2xl md:text-3xl font-bold">{{ author.fullname or author.username }}</h1>
    <p class="text-sm text-stone-500 mt-1">@{{ author.username }} • {{ total }} bài viết đã xuất bản</p>
  </div>
</div>

<div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
  {% for a in articles %}
  <article class="bg-white border border-stone-200 rounded-lg overflow-hidden hover:shadow-md transition flex flex-col">
    <a href="{{ url_for('article', slug=a.slug) }}" class="block aspect-[16/10] overflow-hidden bg-stone-100">
      <img src="{{ a.cover }}" class="w-full h-full object-cover hover:scale-105 transition duration-500" alt="">
    </a>
    <div class="p-4 flex-1 flex flex-col">
      <span class="text-[11px] font-bold uppercase text-[#C0292B]">{{ a.category_name }}</span>
      <a href="{{ url_for('article', slug=a.slug) }}" class="font-serif text-lg font-bold mt-1 leading-snug hover:text-[#C0292B] transition line-clamp-2">{{ a.title }}</a>
      <p class="text-sm text-zinc-600 mt-2 line-clamp-2">{{ a.summary }}</p>
      <p class="text-xs text-stone-400 mt-3">{{ a.published_at|dt('%d/%m/%Y') }} • {{ a.views }} xem</p>
    </div>
  </article>
  {% else %}
  <p class="text-stone-500">Tác giả chưa có bài viết nào được xuất bản.</p>
  {% endfor %}
</div>
{% endblock %}
"""

TEMPLATES["about.html"] = """{% extends "public_base.html" %}
{% block title %}Giới thiệu — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="max-w-3xl mx-auto bg-white border border-stone-200 rounded-xl p-6 md:p-10">
  <p class="text-xs uppercase tracking-widest text-[#C0292B] font-bold">Về chúng tôi</p>
  <h1 class="font-serif text-3xl md:text-4xl font-bold mt-1 mb-4">Giới thiệu {{ settings.site_name }}</h1>
  <p class="text-zinc-700 leading-relaxed mb-4 text-[17px]">{{ settings.description }}</p>
  <p class="text-zinc-700 leading-relaxed mb-4">Chúng tôi cập nhật tin tức liên tục trong ngày, với đội ngũ phóng viên, biên tập viên nhiều kinh nghiệm và quy trình kiểm duyệt nội dung chặt chẽ.</p>
  <h2 class="font-serif text-2xl font-bold mt-8 mb-3">Thông tin tòa soạn</h2>
  <ul class="space-y-2 text-zinc-700">
    <li><b>Địa chỉ:</b> {{ settings.address }}</li>
    <li><b>Điện thoại:</b> {{ settings.contact_phone }}</li>
    <li><b>Email:</b> {{ settings.contact_email }}</li>
  </ul>
  <div class="mt-8">
    <a href="{{ url_for('contact') }}" class="inline-block bg-[#C0292B] text-white px-6 py-2.5 rounded font-semibold hover:bg-[#a81f21] transition">Liên hệ tòa soạn</a>
  </div>
</div>
{% endblock %}
"""

TEMPLATES["contact.html"] = """{% extends "public_base.html" %}
{% block title %}Liên hệ — {{ settings.site_name }}{% endblock %}
{% block content %}
<div class="max-w-2xl mx-auto bg-white border border-stone-200 rounded-xl p-6 md:p-8">
  <p class="text-xs uppercase tracking-widest text-[#C0292B] font-bold">Liên hệ</p>
  <h1 class="font-serif text-3xl font-bold mt-1 mb-2">Gửi thông tin tới tòa soạn</h1>
  <p class="text-sm text-stone-500 mb-6">Bạn có tin bài, góp ý hoặc muốn hợp tác quảng cáo? Hãy gửi tin nhắn cho chúng tôi.</p>
  <form method="POST" class="space-y-4">
    <div>
      <label class="block text-sm font-semibold mb-1">Họ và tên</label>
      <input name="name" required class="w-full px-3.5 py-2.5 border border-stone-300 rounded focus:outline-none focus:border-[#C0292B]">
    </div>
    <div>
      <label class="block text-sm font-semibold mb-1">Email</label>
      <input name="email" type="email" required class="w-full px-3.5 py-2.5 border border-stone-300 rounded focus:outline-none focus:border-[#C0292B]">
    </div>
    <div>
      <label class="block text-sm font-semibold mb-1">Nội dung</label>
      <textarea name="message" rows="5" required class="w-full px-3.5 py-2.5 border border-stone-300 rounded focus:outline-none focus:border-[#C0292B]"></textarea>
    </div>
    <button class="bg-[#C0292B] text-white font-semibold px-6 py-2.5 rounded hover:bg-[#a81f21] transition">Gửi liên hệ</button>
  </form>
  <div class="mt-8 pt-6 border-t border-stone-200 text-sm text-stone-600 space-y-1">
    <p><b>Hotline:</b> {{ settings.contact_phone }}</p>
    <p><b>Email:</b> {{ settings.contact_email }}</p>
    <p><b>Địa chỉ:</b> {{ settings.address }}</p>
  </div>
</div>
{% endblock %}
"""

# ================= ADMIN TEMPLATES =================
TEMPLATES["admin_login.html"] = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Đăng nhập tòa soạn — {{ settings.site_name }}</title>
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=Playfair+Display:wght@700&display=swap" rel="stylesheet">
<style>body{font-family:'Be Vietnam Pro',sans-serif;}</style>
</head>
<body class="min-h-screen bg-stone-950 flex items-center justify-center p-4">
  <div class="w-full max-w-sm">
    <div class="text-center mb-6">
      <p class="font-serif text-3xl font-bold text-white">{{ settings.site_name }}</p>
      <p class="text-stone-400 text-sm mt-1">Hệ thống quản trị tòa soạn</p>
    </div>
    {% with msgs = get_flashed_messages(with_categories=true) %}
      {% for cat,msg in msgs %}
        <div class="mb-3 px-4 py-2.5 rounded text-sm {{ 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' if cat=='success' else 'bg-red-500/10 text-red-400 border border-red-500/30' }}">{{ msg }}</div>
      {% endfor %}
    {% endwith %}
    <form method="POST" class="bg-stone-900 border border-stone-800 rounded-2xl p-6 space-y-4">
      <div>
        <label class="block text-xs text-stone-400 mb-1.5 font-semibold">Tên đăng nhập</label>
        <input name="username" required autofocus class="w-full px-4 py-2.5 bg-stone-950 border border-stone-800 rounded-lg text-sm text-white focus:outline-none focus:border-red-500">
      </div>
      <div>
        <label class="block text-xs text-stone-400 mb-1.5 font-semibold">Mật khẩu</label>
        <input name="password" type="password" required class="w-full px-4 py-2.5 bg-stone-950 border border-stone-800 rounded-lg text-sm text-white focus:outline-none focus:border-red-500">
      </div>
      <button class="w-full bg-red-600 hover:bg-red-500 text-white font-semibold py-2.5 rounded-lg text-sm transition">Đăng nhập</button>
      
    </form>
    <p class="text-center mt-4"><a href="{{ url_for('index') }}" class="text-xs text-stone-400 hover:text-white">← Về trang chủ báo</a></p>
  </div>
</body>
</html>"""

TEMPLATES["admin_base.html"] = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{% block title %}Quản trị{% endblock %} — {{ settings.site_name }}</title>
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>body{font-family:'Be Vietnam Pro',sans-serif;}</style>
</head>
<body class="bg-stone-100 text-stone-800 min-h-screen">
<div class="flex min-h-screen">
  <aside class="w-60 bg-stone-900 text-stone-300 flex flex-col shrink-0">
    <div class="px-5 py-5 border-b border-stone-800">
      <a href="{{ url_for('admin_dashboard') }}" class="font-serif text-2xl font-bold text-white block">{{ settings.site_name }}</a>
      <p class="text-[11px] text-stone-500 mt-0.5 uppercase tracking-wider">Trang quản trị</p>
    </div>
    <nav class="flex-1 p-3 space-y-1 text-sm">
      <a href="{{ url_for('admin_dashboard') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_dashboard' else '' }}">
        <span>▦</span> Tổng quan
      </a>
      <a href="{{ url_for('admin_articles') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint in ['admin_articles','admin_article_new','admin_article_edit'] else '' }}">
        <span>📰</span> Bài viết
      </a>
      <a href="{{ url_for('admin_article_new') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_article_new' else '' }}">
        <span>✎</span> Viết bài mới
      </a>
      <a href="{{ url_for('admin_categories') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_categories' else '' }}">
        <span>🗂</span> Chuyên mục
      </a>
      <a href="{{ url_for('admin_media') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_media' else '' }}">
        <span>🖼</span> Thư viện ảnh
      </a>
      {% if current_user and current_user.role == 'admin' %}
      <a href="{{ url_for('admin_staff') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_staff' else '' }}">
        <span>👥</span> Nhân sự
      </a>
      <a href="{{ url_for('admin_contacts') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_contacts' else '' }}">
        <span>✉</span> Liên hệ
      </a>
      <a href="{{ url_for('admin_settings') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_settings' else '' }}">
        <span>⚙</span> Cài đặt web
      </a>
      <a href="{{ url_for('admin_logs') }}" class="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-stone-800 transition {{ 'bg-stone-800 text-red-400 font-semibold' if request.endpoint=='admin_logs' else '' }}">
        <span>📋</span> Nhật ký
      </a>
      {% endif %}
    </nav>
    <div class="p-3 border-t border-stone-800 text-sm">
      <p class="text-stone-400 px-3 text-xs mb-1">{{ current_user.fullname or current_user.username }}</p>
      <p class="text-red-400 px-3 text-[11px] uppercase font-bold mb-2">{{ current_user.role }}</p>
      <a href="{{ url_for('index') }}" target="_blank" class="block px-3 py-2 rounded-lg text-stone-300 hover:bg-stone-800 text-xs">↗ Xem trang báo</a>
      <a href="{{ url_for('admin_logout') }}" class="block px-3 py-2 rounded-lg text-red-400 hover:bg-red-500/10 text-xs mt-1">Đăng xuất</a>
    </div>
  </aside>

  <div class="flex-1 flex flex-col min-w-0">
    <header class="bg-white border-b border-stone-200 px-6 py-4 flex items-center justify-between">
      <h1 class="text-lg font-bold text-stone-900">{% block header %}Quản trị{% endblock %}</h1>
      <span class="text-xs text-stone-500">{{ now.strftime('%d/%m/%Y %H:%M') }}</span>
    </header>
    <main class="flex-1 p-6 overflow-auto">
      {% with msgs = get_flashed_messages(with_categories=true) %}
        {% for cat,msg in msgs %}
          <div class="mb-4 px-4 py-3 rounded-lg text-sm {{ 'bg-emerald-50 text-emerald-700 border border-emerald-200' if cat=='success' else 'bg-red-50 text-red-700 border border-red-200' }}">{{ msg }}</div>
        {% endfor %}
      {% endwith %}
      {% block content %}{% endblock %}
    </main>
  </div>
</div>
</body>
</html>"""

TEMPLATES["admin_dashboard.html"] = """{% extends "admin_base.html" %}
{% block title %}Tổng quan{% endblock %}
{% block header %}Tổng quan{% endblock %}
{% block content %}
<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <p class="text-xs text-stone-500 font-semibold uppercase">Tổng bài viết</p>
    <p class="text-3xl font-bold text-stone-900 mt-1">{{ stats.total_articles }}</p>
    <p class="text-xs text-stone-400 mt-1">Đã xuất bản: {{ stats.published }} • Chờ duyệt: {{ stats.pending }} • Nháp: {{ stats.draft }}</p>
  </div>
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <p class="text-xs text-stone-500 font-semibold uppercase">Tổng lượt xem</p>
    <p class="text-3xl font-bold text-red-600 mt-1">{{ stats.total_views }}</p>
    <p class="text-xs text-stone-400 mt-1">Cộng dồn trên mọi bài viết</p>
  </div>
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <p class="text-xs text-stone-500 font-semibold uppercase">Chuyên mục</p>
    <p class="text-3xl font-bold text-stone-900 mt-1">{{ stats.total_cats }}</p>
    <p class="text-xs text-stone-400 mt-1">Danh mục đang hoạt động</p>
  </div>
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <p class="text-xs text-stone-500 font-semibold uppercase">Nhân sự</p>
    <p class="text-3xl font-bold text-stone-900 mt-1">{{ stats.total_users }}</p>
    <p class="text-xs text-stone-400 mt-1">Admin / Biên tập / Phóng viên</p>
  </div>
</div>

<div class="grid lg:grid-cols-3 gap-6 mb-6">
  <div class="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5">
    <h2 class="font-bold text-sm mb-4">Số bài xuất bản 7 ngày qua</h2>
    <div class="flex items-end gap-4 h-44 pt-4">
      {% for b in chart %}
      <div class="flex-1 flex flex-col items-center gap-1">
        <span class="text-xs font-semibold text-stone-600">{{ b.count }}</span>
        <div class="w-full bg-stone-100 rounded-t h-28 flex items-end">
          <div class="w-full bg-[#C0292B] rounded-t" style="height: {{ b.pct }}%"></div>
        </div>
        <span class="text-[11px] text-stone-500">{{ b.label }}</span>
      </div>
      {% endfor %}
    </div>
  </div>
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <h2 class="font-bold text-sm mb-4">Tin nhắn liên hệ mới</h2>
    <div class="space-y-3">
      {% for c in contacts %}
      <div class="text-xs border-b border-stone-100 pb-2">
        <p class="font-semibold text-stone-800">{{ c.name }} <span class="text-stone-400 font-normal">({{ c.email }})</span></p>
        <p class="text-stone-600 mt-0.5 line-clamp-2">{{ c.message }}</p>
        <p class="text-stone-400 mt-1">{{ c.created_at|dt('%d/%m/%Y %H:%M') }}</p>
      </div>
      {% else %}
      <p class="text-xs text-stone-400">Chưa có liên hệ nào.</p>
      {% endfor %}
    </div>
  </div>
</div>

<div class="grid lg:grid-cols-2 gap-6">
  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <div class="flex justify-between items-center mb-4">
      <h2 class="font-bold text-sm">Bài viết gần đây</h2>
      <a href="{{ url_for('admin_articles') }}" class="text-xs text-red-600 font-semibold hover:underline">Xem tất cả →</a>
    </div>
    <table class="w-full text-sm">
      <thead class="text-xs text-stone-500 border-b">
        <tr><th class="text-left py-2">Tiêu đề</th><th class="text-left py-2">Trạng thái</th><th class="text-right py-2">Lượt xem</th></tr>
      </thead>
      <tbody class="divide-y divide-stone-100">
        {% for a in recent_articles %}
        <tr>
          <td class="py-2.5 pr-2">
            <a href="{{ url_for('admin_article_edit', id=a.id) }}" class="font-medium hover:text-red-600">{{ a.title }}</a>
            <p class="text-[11px] text-stone-400">{{ a.author_name }} • {{ a.updated_at|dt('%d/%m/%Y') }}</p>
          </td>
          <td class="py-2.5">
            <span class="text-[11px] px-2 py-0.5 rounded font-semibold
              {{ 'bg-emerald-50 text-emerald-700' if a.status=='published' else 'bg-amber-50 text-amber-700' if a.status=='pending' else 'bg-stone-100 text-stone-600' }}">{{ a.status }}</span>
          </td>
          <td class="text-right py-2.5 text-stone-600">{{ a.views }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>

  <div class="bg-white border border-stone-200 rounded-xl p-5">
    <h2 class="font-bold text-sm mb-4">Hoạt động gần đây</h2>
    <div class="space-y-2.5 text-xs">
      {% for l in logs %}
      <div class="flex justify-between gap-3 border-b border-stone-100 pb-2">
        <span class="text-stone-700"><b>{{ l.username }}</b>: {{ l.action }}</span>
        <span class="text-stone-400 shrink-0">{{ l.created_at|dt('%d/%m %H:%M') }}</span>
      </div>
      {% endfor %}
    </div>
  </div>
</div>
{% endblock %}
"""

TEMPLATES["admin_articles.html"] = """{% extends "admin_base.html" %}
{% block title %}Bài viết{% endblock %}
{% block header %}Quản lý bài viết{% endblock %}
{% block content %}
<div class="bg-white border border-stone-200 rounded-xl p-5">
  <div class="flex flex-col md:flex-row md:items-center justify-between gap-3 mb-5">
    <form method="GET" class="flex flex-wrap gap-2 text-sm">
      <input name="q" value="{{ request.args.get('q','') }}" placeholder="Tìm tiêu đề..." class="px-3 py-2 border border-stone-300 rounded-lg w-48">
      <select name="status" class="px-3 py-2 border border-stone-300 rounded-lg">
        <option value="">Tất cả trạng thái</option>
        <option value="published" {{ 'selected' if request.args.get('status')=='published' }}>Đã xuất bản</option>
        <option value="pending" {{ 'selected' if request.args.get('status')=='pending' }}>Chờ duyệt</option>
        <option value="draft" {{ 'selected' if request.args.get('status')=='draft' }}>Nháp</option>
      </select>
      <select name="category_id" class="px-3 py-2 border border-stone-300 rounded-lg">
        <option value="">Tất cả chuyên mục</option>
        {% for c in categories %}
        <option value="{{ c.id }}" {{ 'selected' if request.args.get('category_id')|string == c.id|string }}>{{ c.name }}</option>
        {% endfor %}
      </select>
      {% if current_user.role in ['admin','editor'] %}
      <select name="author_id" class="px-3 py-2 border border-stone-300 rounded-lg">
        <option value="">Tất cả tác giả</option>
        {% for u in authors %}
        <option value="{{ u.id }}" {{ 'selected' if request.args.get('author_id')|string == u.id|string }}>{{ u.fullname or u.username }}</option>
        {% endfor %}
      </select>
      {% endif %}
      <button class="px-4 py-2 bg-stone-800 text-white rounded-lg font-semibold hover:bg-stone-700">Lọc</button>
    </form>
    <a href="{{ url_for('admin_article_new') }}" class="bg-red-600 hover:bg-red-500 text-white px-4 py-2 rounded-lg font-semibold text-sm text-center">+ Viết bài mới</a>
  </div>

  <div class="overflow-x-auto">
    <table class="w-full text-sm">
      <thead class="text-xs text-stone-500 border-b">
        <tr>
          <th class="text-left py-2.5 pr-2">ID</th>
          <th class="text-left py-2.5 pr-2">Tiêu đề</th>
          <th class="text-left py-2.5 pr-2">Chuyên mục</th>
          <th class="text-left py-2.5 pr-2">Tác giả</th>
          <th class="text-left py-2.5 pr-2">Trạng thái</th>
          <th class="text-right py-2.5 pr-2">Xem</th>
          <th class="text-right py-2.5">Hành động</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-stone-100">
        {% for a in articles %}
        <tr class="hover:bg-stone-50">
          <td class="py-3 pr-2 text-stone-500">#{{ a.id }}</td>
          <td class="py-3 pr-2 max-w-xs">
            <a href="{{ url_for('admin_article_edit', id=a.id) }}" class="font-semibold hover:text-red-600">{{ a.title }}</a>
            <p class="text-[11px] text-stone-400">Cập nhật: {{ a.updated_at|dt('%d/%m/%Y %H:%M') }}</p>
          </td>
          <td class="py-3 pr-2 text-stone-600">{{ a.category_name or '—' }}</td>
          <td class="py-3 pr-2 text-stone-600">{{ a.author_name }}</td>
          <td class="py-3 pr-2">
            <span class="text-[11px] px-2 py-0.5 rounded font-semibold
              {{ 'bg-emerald-50 text-emerald-700' if a.status=='published' else 'bg-amber-50 text-amber-700' if a.status=='pending' else 'bg-stone-100 text-stone-600' }}">{{ a.status }}</span>
          </td>
          <td class="py-3 pr-2 text-right text-stone-600">{{ a.views }}</td>
          <td class="py-3 text-right whitespace-nowrap">
            {% if a.status == 'published' %}
              <a href="{{ url_for('article', slug=a.slug) }}" target="_blank" class="text-xs text-stone-600 hover:text-red-600 mr-2">Xem</a>
            {% else %}
              <a href="{{ url_for('article', slug=a.slug) }}?preview=1" target="_blank" class="text-xs text-stone-600 hover:text-red-600 mr-2">Xem trước</a>
            {% endif %}
            <a href="{{ url_for('admin_article_edit', id=a.id) }}" class="text-xs text-blue-600 hover:underline mr-2">Sửa</a>
            {% if current_user.role in ['admin','editor'] %}
              {% if a.status != 'published' %}
              <form method="POST" action="{{ url_for('admin_article_status', id=a.id) }}" class="inline">
                <input type="hidden" name="status" value="published">
                <button class="text-xs text-emerald-600 hover:underline mr-2">Duyệt</button>
              </form>
              {% else %}
              <form method="POST" action="{{ url_for('admin_article_status', id=a.id) }}" class="inline">
                <input type="hidden" name="status" value="draft">
                <button class="text-xs text-amber-600 hover:underline mr-2">Gỡ bài</button>
              </form>
              {% endif %}
            {% endif %}
            <form method="POST" action="{{ url_for('admin_article_delete', id=a.id) }}" class="inline" onsubmit="return confirm('Xoá bài viết này?')">
              <button class="text-xs text-red-600 hover:underline">Xoá</button>
            </form>
          </td>
        </tr>
        {% else %}
        <tr><td colspan="7" class="py-10 text-center text-stone-400">Không có bài viết nào.</td></tr>
        {% endfor %}
      </tbody>
    </table>
  </div>

  {% if total_pages > 1 %}
  <div class="flex justify-center items-center gap-2 mt-6">
    {% if page > 1 %}<a href="{{ page_url(page-1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">← Trước</a>{% endif %}
    <span class="text-sm text-stone-500">Trang {{ page }} / {{ total_pages }}</span>
    {% if page < total_pages %}<a href="{{ page_url(page+1) }}" class="px-3 py-1.5 border border-stone-300 rounded text-sm">Sau →</a>{% endif %}
  </div>
  {% endif %}
</div>
{% endblock %}
"""

TEMPLATES["admin_article_form.html"] = """{% extends "admin_base.html" %}
{% block title %}{{ 'Sửa bài' if article else 'Viết bài mới' }}{% endblock %}
{% block header %}{{ 'Sửa bài viết' if article else 'Viết bài mới' }}{% endblock %}
{% block content %}
<form method="POST" enctype="multipart/form-data" class="grid lg:grid-cols-3 gap-6">
  <div class="lg:col-span-2 space-y-5">

    <div class="bg-white border border-stone-200 rounded-xl p-5 space-y-4">
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Tiêu đề bài viết *</label>
        <input name="title" required value="{{ article.title if article else '' }}"
               placeholder="Nhập tiêu đề bài báo..."
               class="w-full px-3.5 py-2.5 border border-stone-300 rounded-lg text-lg font-serif font-bold focus:outline-none focus:border-red-500">
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Tóm tắt (sapo)</label>
        <textarea name="summary" rows="2" placeholder="Đoạn mở đầu ngắn gọn dưới tiêu đề..."
                  class="w-full px-3.5 py-2.5 border border-stone-300 rounded-lg text-sm focus:outline-none focus:border-red-500">{{ article.summary if article else '' }}</textarea>
      </div>
    </div>

    <div class="bg-white border border-stone-200 rounded-xl overflow-hidden">
      <div class="px-5 py-3 border-b border-stone-200 flex items-center justify-between">
        <h3 class="font-bold text-sm">Nội dung bài viết</h3>
        <div class="flex gap-2 text-xs">
          <button type="button" id="tabEdit" class="px-3 py-1.5 rounded-lg bg-stone-900 text-white font-semibold">Soạn thảo</button>
          <button type="button" id="tabPreview" class="px-3 py-1.5 rounded-lg bg-stone-100 text-stone-700 font-semibold hover:bg-stone-200">Xem trước</button>
        </div>
      </div>

      <div id="editorToolbar" class="flex flex-wrap items-center gap-1 px-3 py-2 bg-stone-50 border-b border-stone-200 text-sm">
        <select onchange="formatBlock(this.value); this.selectedIndex=0;"
                class="px-2 py-1.5 border border-stone-300 rounded bg-white text-xs font-semibold cursor-pointer">
          <option value="">Kiểu đoạn</option>
          <option value="p">Đoạn văn</option>
          <option value="h2">Tiêu đề lớn (H2)</option>
          <option value="h3">Tiêu đề nhỏ (H3)</option>
          <option value="blockquote">Trích dẫn</option>
        </select>
        <span class="w-px h-6 bg-stone-300 mx-1"></span>
        <button type="button" onclick="cmd('bold')" title="In đậm" class="w-8 h-8 rounded hover:bg-stone-200 font-bold">B</button>
        <button type="button" onclick="cmd('italic')" title="In nghiêng" class="w-8 h-8 rounded hover:bg-stone-200 italic font-serif">I</button>
        <button type="button" onclick="cmd('underline')" title="Gạch chân" class="w-8 h-8 rounded hover:bg-stone-200 underline">U</button>
        <button type="button" onclick="cmd('strikeThrough')" title="Gạch ngang" class="w-8 h-8 rounded hover:bg-stone-200 line-through">S</button>
        <span class="w-px h-6 bg-stone-300 mx-1"></span>
        <button type="button" onclick="cmd('justifyLeft')" title="Căn trái" class="w-8 h-8 rounded hover:bg-stone-200">⯇</button>
        <button type="button" onclick="cmd('justifyCenter')" title="Căn giữa" class="w-8 h-8 rounded hover:bg-stone-200">≡</button>
        <button type="button" onclick="cmd('justifyRight')" title="Căn phải" class="w-8 h-8 rounded hover:bg-stone-200">⯈</button>
        <span class="w-px h-6 bg-stone-300 mx-1"></span>
        <button type="button" onclick="cmd('insertUnorderedList')" title="Danh sách dấu chấm" class="px-2 h-8 rounded hover:bg-stone-200 text-xs font-semibold">• Danh sách</button>
        <button type="button" onclick="cmd('insertOrderedList')" title="Danh sách số" class="px-2 h-8 rounded hover:bg-stone-200 text-xs font-semibold">1. Danh sách</button>
        <span class="w-px h-6 bg-stone-300 mx-1"></span>
        <button type="button" onclick="insertLink()" title="Chèn link" class="px-2.5 h-8 rounded hover:bg-stone-200 text-xs font-semibold">🔗 Link</button>
        <button type="button" onclick="document.getElementById('imageInput').click()" title="Chèn ảnh" class="px-2.5 h-8 rounded hover:bg-stone-200 text-xs font-semibold">🖼 Ảnh</button>
        <button type="button" onclick="insertVideo()" title="Chèn video YouTube" class="px-2.5 h-8 rounded hover:bg-stone-200 text-xs font-semibold">▶ Video</button>
        <button type="button" onclick="cmd('removeFormat')" title="Xoá định dạng" class="px-2.5 h-8 rounded hover:bg-stone-200 text-xs font-semibold">✕ Xoá format</button>
        <button type="button" onclick="toggleHTML()" title="Xem mã HTML" class="px-2.5 h-8 rounded hover:bg-stone-200 text-xs font-semibold ml-auto">&lt;/&gt; HTML</button>
      </div>

      <div id="editorArea" contenteditable="true"
           class="min-h-[460px] max-h-[700px] overflow-y-auto p-5 focus:outline-none text-[16px] leading-relaxed text-stone-800"
           style="font-family:'Be Vietnam Pro',sans-serif;"
           data-placeholder="Bắt đầu viết nội dung bài báo tại đây...">{{ article.content|safe if article else '' }}</div>

      <div id="previewArea" class="hidden min-h-[460px] max-h-[700px] overflow-y-auto p-5 bg-stone-50"></div>
      <textarea id="htmlArea" class="hidden w-full min-h-[460px] p-4 font-mono text-xs bg-stone-900 text-emerald-300 focus:outline-none"></textarea>
      <textarea name="content" id="contentInput" class="hidden"></textarea>
    </div>

    <div class="bg-white border border-stone-200 rounded-xl p-5 grid sm:grid-cols-2 gap-4">
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Tags (cách nhau bằng dấu phẩy)</label>
        <input name="tags" value="{{ article.tags if article else '' }}" placeholder="thời sự, hà nội, giao thông"
               class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Meta description (SEO)</label>
        <input name="meta_desc" value="{{ article.meta_desc if article else '' }}" placeholder="Mô tả ngắn cho Google..."
               class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
    </div>
  </div>

  <div class="space-y-5">
    <div class="bg-white border border-stone-200 rounded-xl p-5 space-y-4">
      <h3 class="font-bold text-sm">Xuất bản</h3>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Trạng thái</label>
        <select name="status" class="w-full px-3.5 py-2.5 border border-stone-300 rounded-lg text-sm">
          <option value="draft" {{ 'selected' if article and article.status=='draft' }}>Nháp</option>
          <option value="pending" {{ 'selected' if article and article.status=='pending' }}>Chờ duyệt</option>
          {% if current_user.role in ['admin','editor'] %}
          <option value="published" {{ 'selected' if article and article.status=='published' }}>Xuất bản</option>
          {% endif %}
        </select>
        {% if current_user.role == 'author' %}
        <p class="text-[11px] text-stone-400 mt-1.5">Phóng viên gửi bài ở trạng thái Nháp hoặc Chờ duyệt. Biên tập viên sẽ duyệt đăng.</p>
        {% endif %}
      </div>
      <div class="flex flex-col gap-2 pt-1">
        <button type="submit" class="bg-red-600 hover:bg-red-500 text-white font-semibold py-2.5 rounded-lg text-sm transition">{{ 'Lưu cập nhật' if article else 'Lưu bài viết' }}</button>
        <a href="{{ url_for('admin_articles') }}" class="text-center py-2 rounded-lg text-sm text-stone-600 hover:bg-stone-100">Huỷ</a>
      </div>
    </div>

    <div class="bg-white border border-stone-200 rounded-xl p-5 space-y-4">
      <h3 class="font-bold text-sm">Chuyên mục & Ảnh cover</h3>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Chuyên mục</label>
        <select name="category_id" class="w-full px-3.5 py-2.5 border border-stone-300 rounded-lg text-sm">
          {% for c in categories %}
          <option value="{{ c.id }}" {{ 'selected' if article and article.category_id==c.id }}>{{ c.name }}</option>
          {% endfor %}
        </select>
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1.5">Ảnh cover (upload)</label>
        <input type="file" name="cover" accept="image/*"
               class="w-full text-xs text-stone-600 file:mr-3 file:py-2 file:px-3 file:rounded-lg file:border-0 file:bg-stone-800 file:text-white hover:file:bg-stone-700">
        {% if article and article.cover %}
        <img src="{{ article.cover }}" class="mt-3 w-full h-32 object-cover rounded-lg border border-stone-200" alt="">
        {% endif %}
      </div>
    </div>
  </div>
</form>

<input type="file" id="imageInput" accept="image/*" class="hidden">

<style>
  #editorArea:empty:before { content: attr(data-placeholder); color:#a8a29e; pointer-events:none; }
  #editorArea:focus { outline:none; }
  #editorArea h2 { font-family:'Playfair Display',serif; font-size:26px; font-weight:700; margin:20px 0 10px; color:#111; }
  #editorArea h3 { font-size:20px; font-weight:700; margin:16px 0 8px; }
  #editorArea blockquote { border-left:4px solid #C0292B; padding:10px 18px; margin:16px 0; background:#F2EEE4; font-style:italic; }
  #editorArea ul, #editorArea ol { margin-left:24px; margin-bottom:12px; }
  #editorArea li { margin-bottom:4px; }
  #editorArea img { max-width:100%; border-radius:6px; margin:12px auto; display:block; }
  #editorArea a { color:#C0292B; text-decoration:underline; }
  #editorArea p { margin-bottom:12px; }
  #previewArea p { margin-bottom:1.1rem; line-height:1.85; font-size:17px; color:#262626; }
  #previewArea h2 { font-family:'Playfair Display',serif; font-size:27px; font-weight:700; margin:28px 0 12px; }
  #previewArea blockquote { border-left:4px solid #C0292B; padding:12px 20px; margin:20px 0; background:#F2EEE4; font-style:italic; font-size:18px; }
  #previewArea img { max-width:100%; border-radius:6px; margin:18px auto; display:block; }
  #previewArea ul, #previewArea ol { margin:12px 0 18px 24px; line-height:1.8; }
</style>

<script>
  const editorArea = document.getElementById('editorArea');
  const previewArea = document.getElementById('previewArea');
  const htmlArea = document.getElementById('htmlArea');
  const contentInput = document.getElementById('contentInput');
  const editorToolbar = document.getElementById('editorToolbar');
  const tabEdit = document.getElementById('tabEdit');
  const tabPreview = document.getElementById('tabPreview');
  let htmlMode = false;

  function cmd(action, value=null) {
    editorArea.focus();
    document.execCommand(action, false, value);
    syncContent();
  }
  function formatBlock(tag) {
    if (!tag) return;
    editorArea.focus();
    document.execCommand('formatBlock', false, tag);
    syncContent();
  }
  function insertLink() {
    const url = prompt('Nhập URL liên kết (VD: https://example.com):');
    if (!url) return;
    editorArea.focus();
    document.execCommand('createLink', false, url);
    syncContent();
  }
  function insertVideo() {
    const url = prompt('Dán link video YouTube (VD: https://www.youtube.com/watch?v=xxxxxxx):');
    if (!url) return;
    const m = url.match(/(?:youtube\\.com\\/watch\\?v=|youtu\\.be\\/|youtube\\.com\\/embed\\/)([^&\\n?#]+)/);
    if (!m) { alert('Link YouTube không hợp lệ.'); return; }
    insertHTML('<p><iframe width="100%" height="420" src="https://www.youtube.com/embed/' + m[1] + '" frameborder="0" allowfullscreen></iframe></p>');
  }
  function insertHTML(html) {
    editorArea.focus();
    document.execCommand('insertHTML', false, html);
    syncContent();
  }
  function syncContent() {
    if (!htmlMode) htmlArea.value = editorArea.innerHTML;
    else editorArea.innerHTML = htmlArea.value;
    contentInput.value = editorArea.innerHTML;
  }

  document.getElementById('imageInput').addEventListener('change', async function () {
    const file = this.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await fetch('{{ url_for("admin_upload") }}', { method: 'POST', body: fd });
      const data = await res.json();
      if (data.location) insertHTML('<p><img src="' + data.location + '" alt=""></p>');
      else alert('Upload ảnh thất bại.');
    } catch (e) { alert('Lỗi upload ảnh: ' + e.message); }
    this.value = '';
  });

  function toggleHTML() {
    htmlMode = !htmlMode;
    if (htmlMode) {
      htmlArea.value = editorArea.innerHTML;
      editorArea.classList.add('hidden');
      htmlArea.classList.remove('hidden');
    } else {
      editorArea.innerHTML = htmlArea.value;
      htmlArea.classList.add('hidden');
      editorArea.classList.remove('hidden');
    }
  }

  tabPreview.addEventListener('click', () => {
    syncContent();
    previewArea.innerHTML = editorArea.innerHTML;
    previewArea.classList.remove('hidden');
    editorArea.classList.add('hidden');
    htmlArea.classList.add('hidden');
    editorToolbar.classList.add('opacity-40', 'pointer-events-none');
    tabPreview.classList.add('bg-stone-900', 'text-white');
    tabPreview.classList.remove('bg-stone-100', 'text-stone-700');
    tabEdit.classList.remove('bg-stone-900', 'text-white');
    tabEdit.classList.add('bg-stone-100', 'text-stone-700');
  });
  tabEdit.addEventListener('click', () => {
    previewArea.classList.add('hidden');
    if (!htmlMode) editorArea.classList.remove('hidden');
    else htmlArea.classList.remove('hidden');
    editorToolbar.classList.remove('opacity-40', 'pointer-events-none');
    tabEdit.classList.add('bg-stone-900', 'text-white');
    tabEdit.classList.remove('bg-stone-100', 'text-stone-700');
    tabPreview.classList.remove('bg-stone-900', 'text-white');
    tabPreview.classList.add('bg-stone-100', 'text-stone-700');
  });

  document.querySelector('form').addEventListener('submit', function() {
    if (htmlMode) editorArea.innerHTML = htmlArea.value;
    contentInput.value = editorArea.innerHTML;
  });

  syncContent();
</script>
{% endblock %}
"""

TEMPLATES["admin_categories.html"] = """{% extends "admin_base.html" %}
{% block title %}Chuyên mục{% endblock %}
{% block header %}Quản lý chuyên mục{% endblock %}
{% block content %}
<div class="grid lg:grid-cols-3 gap-6">
  <div class="bg-white border border-stone-200 rounded-xl p-5 h-fit">
    <h2 class="font-bold text-sm mb-4">{{ 'Sửa chuyên mục' if edit_cat else 'Thêm chuyên mục mới' }}</h2>
    <form method="POST" action="{{ url_for('admin_category_save') }}" class="space-y-3.5">
      <input type="hidden" name="id" value="{{ edit_cat.id if edit_cat else '' }}">
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Tên chuyên mục *</label>
        <input name="name" required value="{{ edit_cat.name if edit_cat else '' }}" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Slug (tự tạo nếu để trống)</label>
        <input name="slug" value="{{ edit_cat.slug if edit_cat else '' }}" placeholder="cong-nghe" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Mô tả</label>
        <textarea name="description" rows="2" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">{{ edit_cat.description if edit_cat else '' }}</textarea>
      </div>
      <button class="w-full bg-red-600 hover:bg-red-500 text-white font-semibold py-2 rounded-lg text-sm">{{ 'Cập nhật' if edit_cat else 'Thêm chuyên mục' }}</button>
      {% if edit_cat %}
      <a href="{{ url_for('admin_categories') }}" class="block text-center text-xs text-stone-500 hover:text-stone-800">Huỷ sửa</a>
      {% endif %}
    </form>
  </div>

  <div class="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5">
    <h2 class="font-bold text-sm mb-4">Danh sách chuyên mục</h2>
    <table class="w-full text-sm">
      <thead class="text-xs text-stone-500 border-b">
        <tr>
          <th class="text-left py-2">Tên</th>
          <th class="text-left py-2">Slug</th>
          <th class="text-left py-2">Số bài</th>
          <th class="text-right py-2">Hành động</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-stone-100">
        {% for c in categories %}
        <tr>
          <td class="py-3">
            <p class="font-semibold">{{ c.name }}</p>
            <p class="text-xs text-stone-400">{{ c.description or '' }}</p>
          </td>
          <td class="py-3 text-stone-500 text-xs font-mono">{{ c.slug }}</td>
          <td class="py-3">{{ counts.get(c.id, 0) }}</td>
          <td class="py-3 text-right space-x-2">
            <a href="{{ url_for('admin_categories', edit=c.id) }}" class="text-xs text-blue-600 hover:underline">Sửa</a>
            <form method="POST" action="{{ url_for('admin_category_delete', id=c.id) }}" class="inline" onsubmit="return confirm('Xoá chuyên mục này?')">
              <button class="text-xs text-red-600 hover:underline">Xoá</button>
            </form>
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
</div>
{% endblock %}
"""

TEMPLATES["admin_staff.html"] = """{% extends "admin_base.html" %}
{% block title %}Nhân sự{% endblock %}
{% block header %}Quản lý nhân sự{% endblock %}
{% block content %}
<div class="grid lg:grid-cols-3 gap-6">
  <div class="bg-white border border-stone-200 rounded-xl p-5 h-fit">
    <h2 class="font-bold text-sm mb-4">{{ 'Sửa nhân sự' if edit_user else 'Thêm nhân sự mới' }}</h2>
    <form method="POST" action="{{ url_for('admin_staff_save') }}" class="space-y-3.5">
      <input type="hidden" name="id" value="{{ edit_user.id if edit_user else '' }}">
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Tên đăng nhập *</label>
        <input name="username" required value="{{ edit_user.username if edit_user else '' }}" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Họ tên</label>
        <input name="fullname" value="{{ edit_user.fullname if edit_user else '' }}" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Vai trò</label>
        <select name="role" class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
          <option value="author" {{ 'selected' if edit_user and edit_user.role=='author' }}>Author (Phóng viên)</option>
          <option value="editor" {{ 'selected' if edit_user and edit_user.role=='editor' }}>Editor (Biên tập viên)</option>
          <option value="admin" {{ 'selected' if edit_user and edit_user.role=='admin' }}>Admin (Quản trị)</option>
        </select>
      </div>
      <div>
        <label class="block text-xs font-semibold text-stone-500 mb-1">Mật khẩu {{ '(để trống nếu giữ nguyên)' if edit_user else '*' }}</label>
        <input name="password" type="password" {{ '' if edit_user else 'required' }} class="w-full px-3 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <button class="w-full bg-red-600 hover:bg-red-500 text-white font-semibold py-2 rounded-lg text-sm">{{ 'Cập nhật' if edit_user else 'Thêm nhân sự' }}</button>
      {% if edit_user %}
      <a href="{{ url_for('admin_staff') }}" class="block text-center text-xs text-stone-500 hover:text-stone-800">Huỷ sửa</a>
      {% endif %}
    </form>
  </div>

  <div class="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5">
    <h2 class="font-bold text-sm mb-4">Danh sách nhân sự</h2>
    <table class="w-full text-sm">
      <thead class="text-xs text-stone-500 border-b">
        <tr>
          <th class="text-left py-2">Tài khoản</th>
          <th class="text-left py-2">Vai trò</th>
          <th class="text-left py-2">Bài viết</th>
          <th class="text-left py-2">Trạng thái</th>
          <th class="text-right py-2">Hành động</th>
        </tr>
      </thead>
      <tbody class="divide-y divide-stone-100">
        {% for u in users %}
        <tr>
          <td class="py-3">
            <p class="font-semibold">{{ u.fullname or u.username }}</p>
            <p class="text-xs text-stone-400">@{{ u.username }}</p>
          </td>
          <td class="py-3">
            <span class="text-[11px] px-2 py-0.5 rounded font-semibold
              {{ 'bg-red-50 text-red-700' if u.role=='admin' else 'bg-blue-50 text-blue-700' if u.role=='editor' else 'bg-stone-100 text-stone-700' }}">{{ u.role }}</span>
          </td>
          <td class="py-3">{{ counts.get(u.id, 0) }}</td>
          <td class="py-3">
            <span class="text-[11px] font-semibold {{ 'text-emerald-600' if u.active else 'text-stone-400' }}">{{ 'Hoạt động' if u.active else 'Đã khoá' }}</span>
          </td>
          <td class="py-3 text-right space-x-2 whitespace-nowrap">
            <a href="{{ url_for('admin_staff', edit=u.id) }}" class="text-xs text-blue-600 hover:underline">Sửa</a>
            {% if u.id != current_user.id %}
            <form method="POST" action="{{ url_for('admin_staff_toggle', id=u.id) }}" class="inline">
              <button class="text-xs text-amber-600 hover:underline">{{ 'Khoá' if u.active else 'Mở' }}</button>
            </form>
            <form method="POST" action="{{ url_for('admin_staff_delete', id=u.id) }}" class="inline" onsubmit="return confirm('Xoá nhân sự này?')">
              <button class="text-xs text-red-600 hover:underline">Xoá</button>
            </form>
            {% endif %}
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
</div>
{% endblock %}
"""

TEMPLATES["admin_media.html"] = """{% extends "admin_base.html" %}
{% block title %}Thư viện ảnh{% endblock %}
{% block header %}Thư viện Media{% endblock %}
{% block content %}
<div class="bg-white border border-stone-200 rounded-xl p-5">
  <p class="text-sm text-stone-500 mb-4">Ảnh được upload trong bài viết hoặc ảnh cover (thư mục lưu trữ tạm trên máy chủ).</p>
  {% if files %}
  <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-4">
    {% for f in files %}
    <div class="border border-stone-200 rounded-lg overflow-hidden bg-stone-50">
      <div class="aspect-[4/3] bg-stone-200 overflow-hidden">
        <img src="{{ f.url }}" class="w-full h-full object-cover" alt="">
      </div>
      <div class="p-2.5">
        <p class="text-[11px] font-mono text-stone-500 truncate">{{ f.name }}</p>
        <p class="text-[11px] text-stone-400 mt-0.5">{{ f.size }} KB</p>
        <div class="flex justify-between items-center mt-2">
          <input value="{{ f.url }}" readonly onclick="this.select()" class="text-[10px] border border-stone-200 rounded px-1.5 py-0.5 w-full mr-2 bg-white">
          <form method="POST" action="{{ url_for('admin_media_delete') }}" onsubmit="return confirm('Xoá ảnh này?')">
            <input type="hidden" name="filename" value="{{ f.name }}">
            <button class="text-[11px] text-red-600 hover:underline shrink-0">Xoá</button>
          </form>
        </div>
      </div>
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="py-10 text-center text-stone-400">Chưa có ảnh nào được upload.</p>
  {% endif %}
</div>
{% endblock %}
"""

TEMPLATES["admin_settings.html"] = """{% extends "admin_base.html" %}
{% block title %}Cài đặt{% endblock %}
{% block header %}Cài đặt website{% endblock %}
{% block content %}
<div class="max-w-2xl bg-white border border-stone-200 rounded-xl p-6">
  <form method="POST" class="space-y-4">
    <div>
      <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Tên website</label>
      <input name="site_name" value="{{ settings.site_name }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
    </div>
    <div>
      <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Slogan</label>
      <input name="slogan" value="{{ settings.slogan }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
    </div>
    <div>
      <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Mô tả website</label>
      <textarea name="description" rows="3" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">{{ settings.description }}</textarea>
    </div>
    <div class="grid sm:grid-cols-2 gap-4">
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Email liên hệ</label>
        <input name="contact_email" value="{{ settings.contact_email }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Điện thoại</label>
        <input name="contact_phone" value="{{ settings.contact_phone }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
    </div>
    <div>
      <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Địa chỉ</label>
      <input name="address" value="{{ settings.address }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
    </div>
    <div class="grid sm:grid-cols-2 gap-4">
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Link Facebook</label>
        <input name="facebook" value="{{ settings.facebook }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
      <div>
        <label class="block text-xs font-bold uppercase text-stone-500 mb-1">Link YouTube</label>
        <input name="youtube" value="{{ settings.youtube }}" class="w-full px-3.5 py-2 border border-stone-300 rounded-lg text-sm">
      </div>
    </div>
    <button class="bg-red-600 hover:bg-red-500 text-white font-semibold px-6 py-2.5 rounded-lg text-sm">Lưu cài đặt</button>
  </form>
</div>
{% endblock %}
"""

TEMPLATES["admin_logs.html"] = """{% extends "admin_base.html" %}
{% block title %}Nhật ký{% endblock %}
{% block header %}Nhật ký hoạt động{% endblock %}
{% block content %}
<div class="bg-white border border-stone-200 rounded-xl p-5">
  <table class="w-full text-sm">
    <thead class="text-xs text-stone-500 border-b">
      <tr><th class="text-left py-2 w-40">Thời gian</th><th class="text-left py-2 w-40">Người thực hiện</th><th class="text-left py-2">Hành động</th></tr>
    </thead>
    <tbody class="divide-y divide-stone-100">
      {% for l in logs %}
      <tr>
        <td class="py-2.5 text-stone-500">{{ l.created_at|dt('%d/%m/%Y %H:%M:%S') }}</td>
        <td class="py-2.5 font-semibold">{{ l.username }}</td>
        <td class="py-2.5 text-stone-700">{{ l.action }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

TEMPLATES["admin_contacts.html"] = """{% extends "admin_base.html" %}
{% block title %}Liên hệ{% endblock %}
{% block header %}Tin nhắn liên hệ{% endblock %}
{% block content %}
<div class="bg-white border border-stone-200 rounded-xl p-5">
  <table class="w-full text-sm">
    <thead class="text-xs text-stone-500 border-b">
      <tr><th class="text-left py-2">Người gửi</th><th class="text-left py-2">Nội dung</th><th class="text-left py-2">Thời gian</th><th class="text-right py-2">Hành động</th></tr>
    </thead>
    <tbody class="divide-y divide-stone-100">
      {% for c in contacts %}
      <tr>
        <td class="py-3">
          <p class="font-semibold">{{ c.name }}</p>
          <p class="text-xs text-stone-500">{{ c.email }}</p>
        </td>
        <td class="py-3 text-stone-700 max-w-md">{{ c.message }}</td>
        <td class="py-3 text-stone-500 text-xs">{{ c.created_at|dt('%d/%m/%Y %H:%M') }}</td>
        <td class="py-3 text-right">
          <form method="POST" action="{{ url_for('admin_contact_delete', id=c.id) }}" onsubmit="return confirm('Xoá tin nhắn này?')">
            <button class="text-xs text-red-600 hover:underline">Xoá</button>
          </form>
        </td>
      </tr>
      {% else %}
      <tr><td colspan="4" class="py-10 text-center text-stone-400">Chưa có tin nhắn liên hệ.</td></tr>
      {% endfor %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

# Register loader
app.jinja_loader = DictLoader(TEMPLATES)

# ========================= PUBLIC ROUTES =========================
@app.route("/")
def index():
    page = max(1, int(request.args.get("page", 1)))
    per_page = 9
    featured = query_articles(limit=3)
    total_all = count_articles()
    total_latest = max(0, total_all - 3)
    total_pages = max(1, (total_latest + per_page - 1) // per_page)
    offset = 3 + (page - 1) * per_page
    latest = query_articles(limit=per_page, offset=offset) if total_latest > 0 else []
    sidebar = render_template("_sidebar.html", **get_sidebar_data())
    return render_template("home.html",
                           featured=featured, latest=latest,
                           page=page, total_pages=total_pages,
                           total_latest=total_latest, sidebar=sidebar)

@app.route("/category/<slug>")
def category(slug):
    conn = db()
    cat = conn.execute("SELECT * FROM categories WHERE slug=?", (slug,)).fetchone()
    conn.close()
    if not cat:
        abort(404)
    page = max(1, int(request.args.get("page", 1)))
    per_page = 9
    where = "a.status='published' AND a.category_id=?"
    params = (cat["id"],)
    total = count_articles(where, params)
    total_pages = max(1, (total + per_page - 1) // per_page)
    articles = query_articles(where, params, limit=per_page, offset=(page - 1) * per_page)
    sidebar = render_template("_sidebar.html", **get_sidebar_data())
    return render_template("category.html", category=cat, articles=articles,
                           page=page, total_pages=total_pages, sidebar=sidebar)

@app.route("/article/<slug>")
def article(slug):
    art = get_article_by_slug(slug)
    if not art:
        abort(404)
    u = get_current_user()
    preview = request.args.get("preview") == "1"
    if art["status"] != "published":
        if not (u and u["role"] in ("admin", "editor", "author")):
            abort(404)
    else:
        if not preview:
            conn = db()
            conn.execute("UPDATE articles SET views = views + 1 WHERE id=?", (art["id"],))
            conn.commit()
            conn.close()
            art = get_article_by_slug(slug)

    related = []
    if art["category_id"]:
        related = query_articles("a.status='published' AND a.category_id=? AND a.id!=?",
                                 (art["category_id"], art["id"]), limit=3)
    sidebar = render_template("_sidebar.html", **get_sidebar_data())
    return render_template("article.html", article=art, related=related, sidebar=sidebar)

@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    page = max(1, int(request.args.get("page", 1)))
    per_page = 9
    if q:
        like = f"%{q}%"
        where = "a.status='published' AND (a.title LIKE ? OR a.summary LIKE ? OR a.content LIKE ? OR a.tags LIKE ?)"
        params = (like, like, like, like)
        total = count_articles(where, params)
        total_pages = max(1, (total + per_page - 1) // per_page)
        articles = query_articles(where, params, limit=per_page, offset=(page - 1) * per_page)
    else:
        total = 0
        total_pages = 1
        articles = []
    sidebar = render_template("_sidebar.html", **get_sidebar_data())
    return render_template("search.html", q=q, articles=articles, total=total,
                           page=page, total_pages=total_pages, sidebar=sidebar)

@app.route("/author/<username>")
def author(username):
    conn = db()
    author = conn.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
    conn.close()
    if not author:
        abort(404)
    articles = query_articles("a.status='published' AND a.author_id=?", (author["id"],))
    return render_template("author.html", author=author, articles=articles, total=len(articles))

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        if name and email and message:
            conn = db()
            conn.execute("INSERT INTO contacts(name,email,message) VALUES(?,?,?)", (name, email, message))
            conn.commit()
            conn.close()
            flash("Đã gửi liên hệ tới tòa soạn. Chúng tôi sẽ phản hồi sớm!", "success")
            return redirect(url_for("contact"))
        flash("Vui lòng nhập đầy đủ thông tin.", "error")
    return render_template("contact.html")

# ========================= ADMIN AUTH =========================
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if get_current_user():
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = db()
        u = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        conn.close()
        if u and u["active"] == 1 and check_password_hash(u["password"], password):
            session["uid"] = u["id"]
            add_log("Đăng nhập hệ thống quản trị")
            flash("Đăng nhập thành công. Xin chào " + (u["fullname"] or u["username"]) + "!", "success")
            return redirect(url_for("admin_dashboard"))
        flash("Sai tài khoản hoặc mật khẩu (hoặc tài khoản đã bị khoá).", "error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    if get_current_user():
        add_log("Đăng xuất")
    session.clear()
    flash("Đã đăng xuất.", "success")
    return redirect(url_for("admin_login"))

# ========================= ADMIN DASHBOARD =========================
@app.route("/admin")
@login_required
def admin_dashboard():
    conn = db()
    total_articles = conn.execute("SELECT COUNT(*) c FROM articles").fetchone()["c"]
    published = conn.execute("SELECT COUNT(*) c FROM articles WHERE status='published'").fetchone()["c"]
    pending = conn.execute("SELECT COUNT(*) c FROM articles WHERE status='pending'").fetchone()["c"]
    draft = conn.execute("SELECT COUNT(*) c FROM articles WHERE status='draft'").fetchone()["c"]
    total_views = conn.execute("SELECT COALESCE(SUM(views),0) s FROM articles").fetchone()["s"]
    total_cats = conn.execute("SELECT COUNT(*) c FROM categories").fetchone()["c"]
    total_users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]

    recent_articles = conn.execute("""SELECT a.*, u.fullname AS author_name
        FROM articles a LEFT JOIN users u ON a.author_id=u.id
        ORDER BY a.updated_at DESC LIMIT 5""").fetchall()
    logs = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 8").fetchall()
    contacts = conn.execute("SELECT * FROM contacts ORDER BY id DESC LIMIT 5").fetchall()

    chart = []
    max_count = 0
    raw = []
    for i in range(6, -1, -1):
        d = (datetime.now() - timedelta(days=i))
        day_str = d.strftime("%Y-%m-%d")
        cnt = conn.execute("SELECT COUNT(*) c FROM articles WHERE status='published' AND substr(published_at,1,10)=?", (day_str,)).fetchone()["c"]
        raw.append((d.strftime("%d/%m"), cnt))
        if cnt > max_count:
            max_count = cnt
    for label, cnt in raw:
        pct = int((cnt / max_count) * 100) if max_count else 0
        chart.append({"label": label, "count": cnt, "pct": max(pct, 4)})

    conn.close()
    stats = dict(total_articles=total_articles, published=published, pending=pending,
                 draft=draft, total_views=total_views, total_cats=total_cats, total_users=total_users)
    return render_template("admin_dashboard.html", stats=stats, recent_articles=recent_articles,
                           logs=logs, contacts=contacts, chart=chart)

# ========================= ADMIN ARTICLES =========================
@app.route("/admin/articles")
@login_required
def admin_articles():
    u = get_current_user()
    page = max(1, int(request.args.get("page", 1)))
    per_page = 10
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    cat_id = request.args.get("category_id", "").strip()
    author_id = request.args.get("author_id", "").strip()

    clauses = ["1=1"]
    params = []
    if u["role"] == "author":
        clauses.append("a.author_id=?")
        params.append(u["id"])
    elif author_id:
        clauses.append("a.author_id=?")
        params.append(author_id)
    if q:
        clauses.append("a.title LIKE ?")
        params.append(f"%{q}%")
    if status:
        clauses.append("a.status=?")
        params.append(status)
    if cat_id:
        clauses.append("a.category_id=?")
        params.append(cat_id)

    where = " AND ".join(clauses)
    total = count_articles(where, params)
    total_pages = max(1, (total + per_page - 1) // per_page)
    articles = query_articles(where, params, order="a.updated_at DESC", limit=per_page, offset=(page - 1) * per_page)

    conn = db()
    categories = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    authors = conn.execute("SELECT id, username, fullname FROM users ORDER BY id").fetchall()
    conn.close()
    return render_template("admin_articles.html", articles=articles, categories=categories,
                           authors=authors, page=page, total_pages=total_pages)

@app.route("/admin/articles/new", methods=["GET", "POST"])
@login_required
def admin_article_new():
    u = get_current_user()
    conn = db()
    categories = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            conn.close()
            flash("Tiêu đề không được để trống.", "error")
            return redirect(url_for("admin_article_new"))
        status = request.form.get("status", "draft")
        if u["role"] == "author" and status == "published":
            status = "pending"
            flash("Bài của phóng viên sẽ chuyển sang Chờ duyệt để biên tập viên duyệt.", "success")
        if status not in ("draft", "pending", "published"):
            status = "draft"
        slug = unique_slug(conn, "articles", slugify(title))
        cover = save_upload(request.files.get("cover")) or ""
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pub_str = now_str if status == "published" else None
        conn.execute("""INSERT INTO articles
            (title,slug,category_id,author_id,cover,summary,content,tags,meta_desc,status,views,created_at,updated_at,published_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (title, slug, request.form.get("category_id") or None, u["id"],
             cover, request.form.get("summary", "").strip(), request.form.get("content", ""),
             request.form.get("tags", "").strip(), request.form.get("meta_desc", "").strip(),
             status, 0, now_str, now_str, pub_str))
        conn.commit()
        conn.close()
        add_log(f"Đăng bài mới: {title} ({status})")
        flash("Đã tạo bài viết thành công.", "success")
        return redirect(url_for("admin_articles"))
    conn.close()
    return render_template("admin_article_form.html", article=None, categories=categories)

@app.route("/admin/articles/<int:id>/edit", methods=["GET", "POST"])
@login_required
def admin_article_edit(id):
    u = get_current_user()
    conn = db()
    art = conn.execute("""SELECT a.*, c.name AS category_name, u2.fullname AS author_name
        FROM articles a LEFT JOIN categories c ON a.category_id=c.id
        LEFT JOIN users u2 ON a.author_id=u2.id WHERE a.id=?""", (id,)).fetchone()
    categories = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    if not art:
        conn.close()
        abort(404)
    if not can_edit_article(u, art):
        conn.close()
        flash("Bạn không có quyền sửa bài viết này.", "error")
        return redirect(url_for("admin_articles"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            conn.close()
            flash("Tiêu đề không được để trống.", "error")
            return redirect(url_for("admin_article_edit", id=id))
        status = request.form.get("status", "draft")
        if u["role"] == "author" and status == "published":
            status = "pending"
        if status not in ("draft", "pending", "published"):
            status = "draft"
        new_slug = unique_slug(conn, "articles", slugify(title), current_id=id)
        cover = art["cover"]
        new_cover = save_upload(request.files.get("cover"))
        if new_cover:
            cover = new_cover
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pub_at = art["published_at"]
        if status == "published" and not pub_at:
            pub_at = now_str
        conn.execute("""UPDATE articles SET title=?, slug=?, category_id=?, cover=?, summary=?,
                        content=?, tags=?, meta_desc=?, status=?, updated_at=?, published_at=?
                        WHERE id=?""",
                     (title, new_slug, request.form.get("category_id") or None, cover,
                      request.form.get("summary", "").strip(), request.form.get("content", ""),
                      request.form.get("tags", "").strip(), request.form.get("meta_desc", "").strip(),
                      status, now_str, pub_at, id))
        conn.commit()
        conn.close()
        add_log(f"Cập nhật bài viết #{id}: {title} ({status})")
        flash("Đã cập nhật bài viết.", "success")
        return redirect(url_for("admin_articles"))
    conn.close()
    return render_template("admin_article_form.html", article=art, categories=categories)

@app.route("/admin/articles/<int:id>/status", methods=["POST"])
@login_required
def admin_article_status(id):
    u = get_current_user()
    conn = db()
    art = conn.execute("SELECT * FROM articles WHERE id=?", (id,)).fetchone()
    if not art:
        conn.close()
        abort(404)
    if not can_edit_article(u, art):
        conn.close()
        flash("Không có quyền.", "error")
        return redirect(url_for("admin_articles"))
    status = request.form.get("status", "draft")
    if u["role"] == "author" and status == "published":
        status = "pending"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pub_at = art["published_at"] or (now_str if status == "published" else None)
    conn.execute("UPDATE articles SET status=?, updated_at=?, published_at=? WHERE id=?",
                 (status, now_str, pub_at, id))
    conn.commit()
    conn.close()
    add_log(f"Đổi trạng thái bài viết #{id} thành {status}")
    flash("Đã cập nhật trạng thái bài viết.", "success")
    return redirect(request.referrer or url_for("admin_articles"))

@app.route("/admin/articles/<int:id>/delete", methods=["POST"])
@login_required
def admin_article_delete(id):
    u = get_current_user()
    conn = db()
    art = conn.execute("SELECT * FROM articles WHERE id=?", (id,)).fetchone()
    if not art:
        conn.close()
        abort(404)
    if not can_edit_article(u, art):
        conn.close()
        flash("Không có quyền xoá.", "error")
        return redirect(url_for("admin_articles"))
    conn.execute("DELETE FROM articles WHERE id=?", (id,))
    conn.commit()
    conn.close()
    add_log(f"Xoá bài viết #{id}: {art['title']}")
    flash("Đã xoá bài viết.", "success")
    return redirect(url_for("admin_articles"))

# ========================= ADMIN UPLOAD =========================
@app.route("/admin/upload", methods=["POST"])
@login_required
def admin_upload():
    u = get_current_user()
    if u["role"] not in ("admin", "editor", "author"):
        return jsonify(error="Unauthorized"), 401
    f = request.files.get("file")
    url = save_upload(f)
    if not url:
        return jsonify(error="Invalid file"), 400
    add_log("Upload ảnh: " + os.path.basename(url))
    return jsonify(location=url)

# ========================= ADMIN CATEGORIES =========================
@app.route("/admin/categories")
@login_required
def admin_categories():
    conn = db()
    categories = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    counts_rows = conn.execute("SELECT category_id, COUNT(*) c FROM articles GROUP BY category_id").fetchall()
    counts = {r["category_id"]: r["c"] for r in counts_rows}
    edit_id = request.args.get("edit")
    edit_cat = None
    if edit_id:
        edit_cat = conn.execute("SELECT * FROM categories WHERE id=?", (edit_id,)).fetchone()
    conn.close()
    return render_template("admin_categories.html", categories=categories, counts=counts, edit_cat=edit_cat)

@app.route("/admin/categories/save", methods=["POST"])
@login_required
def admin_category_save():
    u = get_current_user()
    if u["role"] not in ("admin", "editor"):
        flash("Không có quyền.", "error")
        return redirect(url_for("admin_dashboard"))
    cid = request.form.get("id")
    name = request.form.get("name", "").strip()
    slug = slugify(request.form.get("slug") or name)
    desc = request.form.get("description", "").strip()
    if not name:
        flash("Tên chuyên mục không được để trống.", "error")
        return redirect(url_for("admin_categories"))
    conn = db()
    if cid:
        slug = unique_slug(conn, "categories", slug, current_id=int(cid))
        conn.execute("UPDATE categories SET name=?, slug=?, description=? WHERE id=?", (name, slug, desc, cid))
        add_log(f"Cập nhật chuyên mục: {name}")
    else:
        slug = unique_slug(conn, "categories", slug)
        conn.execute("INSERT INTO categories(name,slug,description) VALUES(?,?,?)", (name, slug, desc))
        add_log(f"Thêm chuyên mục: {name}")
    conn.commit()
    conn.close()
    flash("Lưu chuyên mục thành công.", "success")
    return redirect(url_for("admin_categories"))

@app.route("/admin/categories/<int:id>/delete", methods=["POST"])
@login_required
def admin_category_delete(id):
    u = get_current_user()
    if u["role"] not in ("admin", "editor"):
        flash("Không có quyền.", "error")
        return redirect(url_for("admin_dashboard"))
    conn = db()
    cnt = conn.execute("SELECT COUNT(*) c FROM articles WHERE category_id=?", (id,)).fetchone()["c"]
    if cnt > 0:
        conn.close()
        flash("Chuyên mục còn bài viết, không thể xoá. Hãy chuyển bài sang chuyên mục khác trước.", "error")
        return redirect(url_for("admin_categories"))
    cat = conn.execute("SELECT name FROM categories WHERE id=?", (id,)).fetchone()
    conn.execute("DELETE FROM categories WHERE id=?", (id,))
    conn.commit()
    conn.close()
    if cat:
        add_log(f"Xoá chuyên mục: {cat['name']}")
    flash("Đã xoá chuyên mục.", "success")
    return redirect(url_for("admin_categories"))

# ========================= ADMIN STAFF =========================
@app.route("/admin/staff")
@roles_required("admin")
def admin_staff():
    conn = db()
    users = conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    counts_rows = conn.execute("SELECT author_id, COUNT(*) c FROM articles GROUP BY author_id").fetchall()
    counts = {r["author_id"]: r["c"] for r in counts_rows}
    edit_id = request.args.get("edit")
    edit_user = None
    if edit_id:
        edit_user = conn.execute("SELECT * FROM users WHERE id=?", (edit_id,)).fetchone()
    conn.close()
    return render_template("admin_staff.html", users=users, counts=counts, edit_user=edit_user)

@app.route("/admin/staff/save", methods=["POST"])
@roles_required("admin")
def admin_staff_save():
    uid = request.form.get("id")
    username = request.form.get("username", "").strip()
    fullname = request.form.get("fullname", "").strip()
    role = request.form.get("role", "author")
    password = request.form.get("password", "")
    if role not in ("admin", "editor", "author"):
        role = "author"
    if not username:
        flash("Tên đăng nhập không được để trống.", "error")
        return redirect(url_for("admin_staff"))
    conn = db()
    if uid:
        existing = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not existing:
            conn.close()
            abort(404)
        if existing["id"] == get_current_user()["id"] and role != "admin":
            conn.close()
            flash("Bạn không thể tự hạ quyền Admin của chính mình.", "error")
            return redirect(url_for("admin_staff"))
        if password:
            conn.execute("UPDATE users SET username=?, fullname=?, role=?, password=? WHERE id=?",
                         (username, fullname, role, generate_password_hash(password), uid))
        else:
            conn.execute("UPDATE users SET username=?, fullname=?, role=? WHERE id=?",
                         (username, fullname, role, uid))
        add_log(f"Cập nhật nhân sự @{username} ({role})")
    else:
        if not password:
            conn.close()
            flash("Cần nhập mật khẩu cho nhân sự mới.", "error")
            return redirect(url_for("admin_staff"))
        if conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
            conn.close()
            flash("Tên đăng nhập đã tồn tại.", "error")
            return redirect(url_for("admin_staff"))
        conn.execute("INSERT INTO users(username,password,fullname,role) VALUES(?,?,?,?)",
                     (username, generate_password_hash(password), fullname, role))
        add_log(f"Thêm nhân sự @{username} ({role})")
    conn.commit()
    conn.close()
    flash("Lưu nhân sự thành công.", "success")
    return redirect(url_for("admin_staff"))

@app.route("/admin/staff/<int:id>/toggle", methods=["POST"])
@roles_required("admin")
def admin_staff_toggle(id):
    if id == get_current_user()["id"]:
        flash("Không thể tự khoá chính mình.", "error")
        return redirect(url_for("admin_staff"))
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE id=?", (id,)).fetchone()
    if not u:
        conn.close()
        abort(404)
    new_active = 0 if u["active"] else 1
    conn.execute("UPDATE users SET active=? WHERE id=?", (new_active, id))
    conn.commit()
    conn.close()
    add_log(f"{'Mở khoá' if new_active else 'Khoá'} tài khoản @{u['username']}")
    flash("Đã cập nhật trạng thái tài khoản.", "success")
    return redirect(url_for("admin_staff"))

@app.route("/admin/staff/<int:id>/delete", methods=["POST"])
@roles_required("admin")
def admin_staff_delete(id):
    if id == get_current_user()["id"]:
        flash("Không thể tự xoá chính mình.", "error")
        return redirect(url_for("admin_staff"))
    conn = db()
    u = conn.execute("SELECT * FROM users WHERE id=?", (id,)).fetchone()
    if not u:
        conn.close()
        abort(404)
    if u["role"] == "admin":
        admin_cnt = conn.execute("SELECT COUNT(*) c FROM users WHERE role='admin' AND active=1").fetchone()["c"]
        if admin_cnt <= 1:
            conn.close()
            flash("Phải còn ít nhất 1 Admin.", "error")
            return redirect(url_for("admin_staff"))
    art_cnt = conn.execute("SELECT COUNT(*) c FROM articles WHERE author_id=?", (id,)).fetchone()["c"]
    if art_cnt > 0:
        conn.close()
        flash("Nhân sự này còn bài viết. Không thể xoá để giữ dữ liệu bài báo.", "error")
        return redirect(url_for("admin_staff"))
    conn.execute("DELETE FROM users WHERE id=?", (id,))
    conn.commit()
    conn.close()
    add_log(f"Xoá nhân sự @{u['username']}")
    flash("Đã xoá nhân sự.", "success")
    return redirect(url_for("admin_staff"))

# ========================= ADMIN MEDIA =========================
@app.route("/admin/media")
@login_required
def admin_media():
    files = []
    if os.path.isdir(UPLOAD_DIR):
        for name in sorted(os.listdir(UPLOAD_DIR), reverse=True):
            path = os.path.join(UPLOAD_DIR, name)
            if os.path.isfile(path):
                size = os.path.getsize(path)
                files.append({
                    "name": name,
                    "url": "/uploads/" + name,
                    "size": round(size / 1024, 1)
                })
    return render_template("admin_media.html", files=files)

@app.route("/admin/media/delete", methods=["POST"])
@login_required
def admin_media_delete():
    u = get_current_user()
    if u["role"] not in ("admin", "editor"):
        flash("Không có quyền.", "error")
        return redirect(url_for("admin_media"))
    filename = os.path.basename(request.form.get("filename", ""))
    path = os.path.join(UPLOAD_DIR, filename)
    if filename and os.path.isfile(path):
        os.remove(path)
        add_log("Xoá ảnh media: " + filename)
        flash("Đã xoá ảnh.", "success")
    else:
        flash("Không tìm thấy ảnh.", "error")
    return redirect(url_for("admin_media"))

# ========================= ADMIN SETTINGS =========================
@app.route("/admin/settings", methods=["GET", "POST"])
@roles_required("admin")
def admin_settings():
    if request.method == "POST":
        keys = ["site_name", "slogan", "description", "contact_email", "contact_phone",
                "address", "facebook", "youtube"]
        conn = db()
        for k in keys:
            v = request.form.get(k, "").strip()
            conn.execute("UPDATE settings SET value=? WHERE key=?", (v, k))
        conn.commit()
        conn.close()
        add_log("Cập nhật cài đặt website")
        flash("Đã lưu cài đặt website.", "success")
        return redirect(url_for("admin_settings"))
    return render_template("admin_settings.html")

# ========================= ADMIN LOGS =========================
@app.route("/admin/logs")
@roles_required("admin")
def admin_logs():
    conn = db()
    logs = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 100").fetchall()
    conn.close()
    return render_template("admin_logs.html", logs=logs)

# ========================= ADMIN CONTACTS =========================
@app.route("/admin/contacts")
@roles_required("admin")
def admin_contacts():
    conn = db()
    contacts = conn.execute("SELECT * FROM contacts ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("admin_contacts.html", contacts=contacts)

@app.route("/admin/contacts/<int:id>/delete", methods=["POST"])
@roles_required("admin")
def admin_contact_delete(id):
    conn = db()
    conn.execute("DELETE FROM contacts WHERE id=?", (id,))
    conn.commit()
    conn.close()
    add_log(f"Xoá tin nhắn liên hệ #{id}")
    flash("Đã xoá tin nhắn.", "success")
    return redirect(url_for("admin_contacts"))

# ========================= RUN =========================
if __name__ == "__main__":
    print("\n" + "=" * 58)
    print("  BÁO VIỆT — WEBSITE TIN TỨC ĐỘNG (FLASK + SQLITE)")
    print("  Trang chủ : http://127.0.0.1:5000")
    print("  Quản trị  : http://127.0.0.1:5000/admin/login")
    print("  Tài khoản mẫu:")
    print("    admin  / admin123   (Quản trị)")
    print("    editor / editor123  (Biên tập viên)")
    print("    author / author123  (Phóng viên)")
    print("=" * 58 + "\n")
    app.run(debug=True, host="127.0.0.1", port=5000)
