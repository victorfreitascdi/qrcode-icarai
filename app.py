import os
import io
from datetime import datetime, timedelta
from urllib.parse import urlparse

from flask import (
    Flask, render_template, request, redirect, url_for, flash,
    send_file, jsonify, session
)
from flask_login import (
    LoginManager, login_user, logout_user, login_required,
    current_user, UserMixin
)
from werkzeug.security import generate_password_hash, check_password_hash
import qrcode as qrcode_lib

import database as db

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', os.urandom(24).hex())

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Faça login para acessar esta página.'


GOOGLE_REVIEW_URL_DEFAULT = 'https://g.page/r/SEU-ID-AQUI/review'


class User(UserMixin):
    def __init__(self, user_row):
        self.id = user_row['id']
        self.username = user_row['username']
        self.nome = user_row['nome']
        self.role = user_row['role']

    def is_admin(self):
        return self.role == 'admin'


@login_manager.user_loader
def load_user(user_id):
    row = db.get_user_by_id(int(user_id))
    return User(row) if row else None


def get_google_review_url():
    return db.get_config('google_review_url') or GOOGLE_REVIEW_URL_DEFAULT


def get_base_url():
    configured = db.get_config('base_url')
    if configured:
        return configured.rstrip('/')
    return request.host_url.rstrip('/') if request else ''


@app.context_processor
def inject_globals():
    return {
        'google_review_url': get_google_review_url(),
        'BASE_URL': get_base_url()
    }


def generate_qr_code(data):
    qr = qrcode_lib.QRCode(
        version=1,
        error_correction=qrcode_lib.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color='#1a5276', back_color='white')
    return img


@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user_row = db.get_user_by_username(username)
        if user_row and check_password_hash(user_row['password_hash'], password):
            user = User(user_row)
            login_user(user, remember=True)
            flash(f'Bem-vindo, {user.nome}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Usuário ou senha inválidos.', 'danger')

    return render_template('login.html')


@app.route('/logout')
def logout():
    logout_user()
    flash('Você saiu do sistema.', 'info')
    return redirect(url_for('login'))


@app.route('/r/<token>')
def redirect_review(token):
    user_row = db.get_user_by_id(int(token))
    if not user_row:
        flash('QR Code inválido.', 'danger')
        return redirect(url_for('login'))

    db.log_scan(
        user_row['id'],
        ip_address=request.remote_addr,
        user_agent=request.headers.get('User-Agent', '')[:200]
    )

    google_url = get_google_review_url()
    return redirect(google_url)


@app.route('/dashboard')
@login_required
def dashboard():
    days = request.args.get('days', '30')
    try:
        days = int(days)
    except ValueError:
        days = 30

    start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
    end_date = datetime.now().strftime('%Y-%m-%d 23:59:59')

    if current_user.is_admin():
        scans_data = db.get_all_scan_counts(start_date, end_date)
        all_users = db.get_all_users()
        total_scans = sum(row['total_scans'] for row in scans_data)
        recent_scans = db.get_recent_scans(50)
    else:
        scans_data = [{
            'id': current_user.id,
            'nome': current_user.nome,
            'username': current_user.username,
            'total_scans': db.get_scan_count(current_user.id, start_date, end_date)
        }]
        all_users = []
        total_scans = scans_data[0]['total_scans']
        recent_scans = None

    return render_template(
        'dashboard.html',
        scans_data=scans_data,
        all_users=all_users,
        total_scans=total_scans,
        days=days,
        recent_scans=recent_scans,
        start_date=start_date,
        end_date=end_date
    )


@app.route('/qrcode/<int:user_id>/image')
@login_required
def qrcode_image(user_id):
    if not current_user.is_admin() and current_user.id != user_id:
        flash('Acesso negado.', 'danger')
        return redirect(url_for('dashboard'))

    user_row = db.get_user_by_id(user_id)
    if not user_row:
        flash('Usuário não encontrado.', 'danger')
        return redirect(url_for('dashboard'))

    base_url = get_base_url()
    redirect_url = f"{base_url}/r/{user_id}"
    img = generate_qr_code(redirect_url)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)

    return send_file(buf, mimetype='image/png')


@app.route('/qrcode/<int:user_id>/download')
@login_required
def qrcode_download(user_id):
    if not current_user.is_admin() and current_user.id != user_id:
        flash('Acesso negado.', 'danger')
        return redirect(url_for('dashboard'))

    user_row = db.get_user_by_id(user_id)
    if not user_row:
        flash('Usuário não encontrado.', 'danger')
        return redirect(url_for('dashboard'))

    base_url = get_base_url()
    redirect_url = f"{base_url}/r/{user_id}"
    img = generate_qr_code(redirect_url)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)

    safe_name = user_row['nome'].replace(' ', '_')
    return send_file(
        buf,
        mimetype='image/png',
        as_attachment=True,
        download_name=f'qrcode_{safe_name}.png'
    )


@app.route('/usuarios')
@login_required
def usuarios():
    if not current_user.is_admin():
        flash('Acesso restrito ao administrador.', 'danger')
        return redirect(url_for('dashboard'))

    users = db.get_all_users()
    return render_template('usuarios.html', users=users)


@app.route('/usuarios/novo', methods=['POST'])
@login_required
def usuario_criar():
    if not current_user.is_admin():
        flash('Acesso restrito ao administrador.', 'danger')
        return redirect(url_for('dashboard'))

    nome = request.form.get('nome', '').strip()
    username = request.form.get('username', '').strip().lower()
    password = request.form.get('password', '').strip()

    if not nome or not username or not password:
        flash('Todos os campos são obrigatórios.', 'danger')
        return redirect(url_for('usuarios'))

    if db.get_user_by_username(username):
        flash('Nome de usuário já existe.', 'danger')
        return redirect(url_for('usuarios'))

    db.create_user(username, generate_password_hash(password), nome)
    flash(f'Funcionário "{nome}" criado com sucesso!', 'success')
    return redirect(url_for('usuarios'))


@app.route('/usuarios/<int:user_id>/excluir', methods=['POST'])
@login_required
def usuario_excluir(user_id):
    if not current_user.is_admin():
        flash('Acesso restrito ao administrador.', 'danger')
        return redirect(url_for('dashboard'))

    if user_id == current_user.id:
        flash('Você não pode excluir seu próprio usuário.', 'danger')
        return redirect(url_for('usuarios'))

    user_row = db.get_user_by_id(user_id)
    if user_row:
        db.delete_user(user_id)
        flash(f'Usuário "{user_row["nome"]}" excluído com sucesso.', 'success')

    return redirect(url_for('usuarios'))


@app.route('/configuracoes', methods=['GET', 'POST'])
@login_required
def configuracoes():
    if not current_user.is_admin():
        flash('Acesso restrito ao administrador.', 'danger')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        google_url = request.form.get('google_review_url', '').strip()
        base_url = request.form.get('base_url', '').strip()

        if google_url:
            db.set_config('google_review_url', google_url)

        if base_url:
            db.set_config('base_url', base_url)
        elif base_url == '' and google_url:
            db.set_config('base_url', '')

        flash('Configurações salvas com sucesso!', 'success')
        return redirect(url_for('configuracoes'))

    current_url = get_google_review_url()
    current_base = db.get_config('base_url') or ''
    return render_template(
        'configuracoes.html',
        google_review_url=current_url,
        base_url=current_base
    )


@app.route('/api/stats')
@login_required
def api_stats():
    days = request.args.get('days', '30')
    try:
        days = int(days)
    except ValueError:
        days = 30

    start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
    end_date = datetime.now().strftime('%Y-%m-%d 23:59:59')

    if current_user.is_admin():
        data = db.get_all_scan_counts(start_date, end_date)
    else:
        data = [{
            'id': current_user.id,
            'nome': current_user.nome,
            'username': current_user.username,
            'total_scans': db.get_scan_count(current_user.id, start_date, end_date)
        }]

    return jsonify([{
        'id': row['id'],
        'nome': row['nome'],
        'username': row['username'],
        'total_scans': row['total_scans']
    } for row in data])


if __name__ == '__main__':
    db.init_db()
    db.seed_admin()
    debug = os.environ.get('FLASK_DEBUG', '1') == '1'
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=debug, host='0.0.0.0', port=port)


db.init_db()
db.seed_admin()
