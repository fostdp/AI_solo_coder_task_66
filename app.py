from flask import Flask, request, jsonify, render_template, g
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
import uuid
import re
import random
import math

app = Flask(__name__)
CORS(app)

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///errand.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'errand-app-secret-key-2024'

db = SQLAlchemy(app)

MIN_RATING_FOR_ACCEPT = 3.0
RATING_WEIGHT_NEW_USER = 5.0


class User(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='runner')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    rating_score = db.Column(db.Float, default=5.0)
    rating_count = db.Column(db.Integer, default=0)
    is_restricted = db.Column(db.Boolean, default=False)
    restricted_until = db.Column(db.DateTime, nullable=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def update_rating(self, new_score):
        if self.rating_count == 0:
            self.rating_score = new_score
        else:
            total_score = self.rating_score * self.rating_count + new_score
            self.rating_score = round(total_score / (self.rating_count + 1), 1)
        self.rating_count += 1

        if self.rating_count >= 3 and self.rating_score < MIN_RATING_FOR_ACCEPT:
            self.is_restricted = True
            self.restricted_until = datetime.utcnow() + timedelta(days=7)

    def can_accept_tasks(self):
        if not self.is_restricted:
            return True
        if self.restricted_until and datetime.utcnow() > self.restricted_until:
            self.is_restricted = False
            self.restricted_until = None
            db.session.commit()
            return True
        return False

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'role': self.role,
            'created_at': self.created_at.isoformat(),
            'rating_score': self.rating_score,
            'rating_count': self.rating_count,
            'is_restricted': self.is_restricted,
            'restricted_until': self.restricted_until.isoformat() if self.restricted_until else None,
            'can_accept': self.can_accept_tasks()
        }


class Task(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = db.Column(db.String(100), nullable=False)
    task_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    price = db.Column(db.Float, nullable=False)
    start_location = db.Column(db.String(200), nullable=False)
    end_location = db.Column(db.String(200), nullable=False)
    contact_phone = db.Column(db.String(20), nullable=False)
    deadline = db.Column(db.DateTime, nullable=True)

    is_urgent = db.Column(db.Boolean, default=False)
    urgent_extra_fee = db.Column(db.Float, default=0.0)

    status = db.Column(db.String(20), default='pending')
    publisher_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    runner_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=True)

    publisher_rated = db.Column(db.Boolean, default=False)
    runner_rated = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    version = db.Column(db.Integer, default=0, nullable=False)

    publisher = db.relationship('User', foreign_keys=[publisher_id], backref='published_tasks')
    runner = db.relationship('User', foreign_keys=[runner_id], backref='accepted_tasks')
    location_tracks = db.relationship('LocationTrack', backref='task', lazy='dynamic', order_by='desc(LocationTrack.created_at)')
    ratings = db.relationship('Rating', backref='task', lazy='dynamic')

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'task_type': self.task_type,
            'description': self.description,
            'price': self.price,
            'start_location': self.start_location,
            'end_location': self.end_location,
            'contact_phone': self.contact_phone,
            'deadline': self.deadline.isoformat() if self.deadline else None,
            'is_urgent': self.is_urgent,
            'urgent_extra_fee': self.urgent_extra_fee,
            'total_price': round(self.price + (self.urgent_extra_fee if self.is_urgent else 0), 2),
            'status': self.status,
            'publisher_id': self.publisher_id,
            'publisher_name': self.publisher.username if self.publisher else None,
            'publisher_rating': self.publisher.rating_score if self.publisher else None,
            'runner_id': self.runner_id,
            'runner_name': self.runner.username if self.runner else None,
            'runner_rating': self.runner.rating_score if self.runner else None,
            'publisher_rated': self.publisher_rated,
            'runner_rated': self.runner_rated,
            'created_at': self.created_at.isoformat(),
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'version': self.version
        }


class Rating(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = db.Column(db.String(36), db.ForeignKey('task.id'), nullable=False)
    from_user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    to_user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    from_user = db.relationship('User', foreign_keys=[from_user_id])
    to_user = db.relationship('User', foreign_keys=[to_user_id])

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'from_user_id': self.from_user_id,
            'from_user_name': self.from_user.username if self.from_user else None,
            'to_user_id': self.to_user_id,
            'to_user_name': self.to_user.username if self.to_user else None,
            'score': self.score,
            'comment': self.comment,
            'created_at': self.created_at.isoformat()
        }


class LocationTrack(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = db.Column(db.String(36), db.ForeignKey('task.id'), nullable=False)
    runner_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)

    start_lat = db.Column(db.Float, nullable=False)
    start_lng = db.Column(db.Float, nullable=False)
    current_lat = db.Column(db.Float, nullable=False)
    current_lng = db.Column(db.Float, nullable=False)
    end_lat = db.Column(db.Float, nullable=False)
    end_lng = db.Column(db.Float, nullable=False)

    progress_percent = db.Column(db.Float, default=0.0)
    estimated_minutes_remaining = db.Column(db.Integer, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'runner_id': self.runner_id,
            'start_lat': self.start_lat,
            'start_lng': self.start_lng,
            'current_lat': self.current_lat,
            'current_lng': self.current_lng,
            'end_lat': self.end_lat,
            'end_lng': self.end_lng,
            'progress_percent': self.progress_percent,
            'estimated_minutes_remaining': self.estimated_minutes_remaining,
            'progress_text': self.get_progress_text(),
            'created_at': self.created_at.isoformat()
        }

    def get_progress_text(self):
        if self.progress_percent <= 0:
            return "骑手已接单，正在前往起点"
        elif self.progress_percent < 30:
            return "骑手正在前往起点取货"
        elif self.progress_percent < 60:
            return "骑手已取货，正在配送中"
        elif self.progress_percent < 90:
            return "即将到达目的地"
        else:
            return "已到达目的地附近"


users_sessions = {}


def generate_random_coordinate(base_lat=None, base_lng=None, variance=0.005):
    if base_lat is None:
        base_lat = 39.9042 + random.uniform(-0.02, 0.02)
    if base_lng is None:
        base_lng = 116.4074 + random.uniform(-0.02, 0.02)
    return (
        base_lat + random.uniform(-variance, variance),
        base_lng + random.uniform(-variance, variance)
    )


def calculate_distance(lat1, lng1, lat2, lng2):
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat/2) * math.sin(dlat/2) + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng/2) * math.sin(dlng/2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json()
    if not data or 'username' not in data or 'password' not in data:
        return jsonify({'error': '用户名和密码不能为空'}), 400

    if User.query.filter_by(username=data['username']).first():
        return jsonify({'error': '用户名已存在'}), 400

    user = User(username=data['username'])
    user.set_password(data['password'])
    user.role = data.get('role', 'runner')

    db.session.add(user)
    db.session.commit()

    return jsonify({
        'message': '注册成功',
        'user': user.to_dict()
    }), 201


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    if not data or 'username' not in data or 'password' not in data:
        return jsonify({'error': '用户名和密码不能为空'}), 400

    user = User.query.filter_by(username=data['username']).first()
    if not user or not user.check_password(data['password']):
        return jsonify({'error': '用户名或密码错误'}), 401

    session_id = str(uuid.uuid4())
    users_sessions[session_id] = user.id

    return jsonify({
        'message': '登录成功',
        'session_id': session_id,
        'user': user.to_dict()
    }), 200


def get_current_user():
    session_id = request.headers.get('X-Session-ID')
    if session_id and session_id in users_sessions:
        user_id = users_sessions[session_id]
        return User.query.get(user_id)
    return None


@app.route('/api/user/me', methods=['GET'])
def get_me():
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401
    return jsonify(user.to_dict()), 200


@app.route('/api/users/<user_id>', methods=['GET'])
def get_user_profile(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404

    ratings = Rating.query.filter_by(to_user_id=user_id).order_by(Rating.created_at.desc()).limit(10).all()

    return jsonify({
        'user': user.to_dict(),
        'recent_ratings': [r.to_dict() for r in ratings]
    }), 200


@app.route('/api/tasks', methods=['GET'])
def get_tasks():
    status = request.args.get('status')
    task_type = request.args.get('type')
    search = request.args.get('search', '').strip()

    query = Task.query

    if status:
        query = query.filter_by(status=status)
    if task_type:
        query = query.filter_by(task_type=task_type)

    if search:
        search_pattern = f'%{search}%'
        query = query.filter(
            db.or_(
                Task.title.like(search_pattern),
                Task.task_type.like(search_pattern),
                Task.start_location.like(search_pattern),
                Task.end_location.like(search_pattern),
                Task.description.like(search_pattern)
            )
        )

    tasks = query.order_by(
        Task.is_urgent.desc(),
        Task.created_at.desc()
    ).all()

    return jsonify([task.to_dict() for task in tasks]), 200


@app.route('/api/tasks/<task_id>', methods=['GET'])
def get_task(task_id):
    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404
    return jsonify(task.to_dict()), 200


def is_valid_phone(phone):
    if not phone:
        return False
    phone = phone.strip()
    pattern = r'^1[3-9]\d{9}$'
    return re.match(pattern, phone) is not None


@app.route('/api/tasks', methods=['POST'])
def create_task():
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    data = request.get_json()

    required_fields = ['title', 'task_type', 'price', 'start_location', 'end_location', 'contact_phone']
    for field in required_fields:
        if field not in data or not str(data.get(field, '')).strip():
            return jsonify({'error': f'{field} 不能为空'}), 400

    contact_phone = data.get('contact_phone', '').strip()
    if not is_valid_phone(contact_phone):
        return jsonify({'error': '请输入正确的11位手机号（以1开头）'}), 400

    is_urgent = data.get('is_urgent', False)
    urgent_extra_fee = float(data.get('urgent_extra_fee', 0)) if is_urgent else 0

    task = Task(
        title=data['title'],
        task_type=data['task_type'],
        description=data.get('description', ''),
        price=float(data['price']),
        start_location=data['start_location'],
        end_location=data['end_location'],
        contact_phone=contact_phone,
        is_urgent=is_urgent,
        urgent_extra_fee=urgent_extra_fee,
        publisher_id=user.id,
        status='pending',
        version=0
    )

    if data.get('deadline'):
        try:
            task.deadline = datetime.fromisoformat(data['deadline'].replace('Z', '+00:00'))
        except:
            return jsonify({'error': '时间格式错误'}), 400

    db.session.add(task)
    db.session.commit()

    return jsonify({
        'message': '任务发布成功',
        'task': task.to_dict()
    }), 201


@app.route('/api/tasks/<task_id>/accept', methods=['POST'])
def accept_task(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    if not user.can_accept_tasks():
        if user.restricted_until:
            return jsonify({
                'error': f'您的评分过低，暂时无法抢单。限制将在 {user.restricted_until.strftime("%Y-%m-%d %H:%M")} 后解除'
            }), 403
        return jsonify({'error': '您暂时无法抢单，请联系管理员'}), 403

    data = request.get_json() or {}
    client_version = data.get('version')

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if client_version is not None and task.version != client_version:
        return jsonify({'error': '任务状态已更新，请刷新后重试'}), 409

    if task.status != 'pending':
        return jsonify({'error': '任务已被接单或已完成'}), 400

    if task.publisher_id == user.id:
        return jsonify({'error': '不能接自己发布的任务'}), 400

    current_version = task.version
    task.status = 'accepted'
    task.runner_id = user.id
    task.accepted_at = datetime.utcnow()
    task.version = current_version + 1

    start_lat, start_lng = generate_random_coordinate()
    end_lat, end_lng = generate_random_coordinate(
        base_lat=start_lat + random.uniform(0.01, 0.03),
        base_lng=start_lng + random.uniform(0.01, 0.03)
    )

    location = LocationTrack(
        task_id=task.id,
        runner_id=user.id,
        start_lat=start_lat,
        start_lng=start_lng,
        current_lat=start_lat,
        current_lng=start_lng,
        end_lat=end_lat,
        end_lng=end_lng,
        progress_percent=0.0,
        estimated_minutes_remaining=random.randint(20, 40)
    )
    db.session.add(location)

    db.session.commit()

    return jsonify({
        'message': '接单成功',
        'task': task.to_dict()
    }), 200


@app.route('/api/tasks/<task_id>/location', methods=['GET'])
def get_task_location(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if task.publisher_id != user.id and task.runner_id != user.id:
        return jsonify({'error': '您没有权限查看此任务的位置'}), 403

    latest_location = LocationTrack.query.filter_by(task_id=task_id).order_by(LocationTrack.created_at.desc()).first()

    if not latest_location:
        return jsonify({'error': '暂无位置信息'}), 404

    return jsonify(latest_location.to_dict()), 200


@app.route('/api/tasks/<task_id>/location/update', methods=['POST'])
def update_task_location(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if task.runner_id != user.id:
        return jsonify({'error': '只有接单的骑手才能更新位置'}), 403

    if task.status != 'accepted':
        return jsonify({'error': '任务不在进行中'}), 400

    latest_location = LocationTrack.query.filter_by(task_id=task_id).order_by(LocationTrack.created_at.desc()).first()
    if not latest_location:
        return jsonify({'error': '位置信息不存在'}), 404

    progress_increment = random.uniform(8, 15)
    new_progress = min(latest_location.progress_percent + progress_increment, 95.0)

    progress_ratio = new_progress / 100.0
    new_lat = latest_location.start_lat + (latest_location.end_lat - latest_location.start_lat) * progress_ratio
    new_lng = latest_location.start_lng + (latest_location.end_lng - latest_location.start_lng) * progress_ratio

    new_lat += random.uniform(-0.0005, 0.0005)
    new_lng += random.uniform(-0.0005, 0.0005)

    remaining_percent = 100 - new_progress
    estimated_remaining = max(1, int(remaining_percent / 3))

    new_location = LocationTrack(
        task_id=task.id,
        runner_id=user.id,
        start_lat=latest_location.start_lat,
        start_lng=latest_location.start_lng,
        current_lat=new_lat,
        current_lng=new_lng,
        end_lat=latest_location.end_lat,
        end_lng=latest_location.end_lng,
        progress_percent=new_progress,
        estimated_minutes_remaining=estimated_remaining
    )

    db.session.add(new_location)
    db.session.commit()

    return jsonify(new_location.to_dict()), 200


@app.route('/api/tasks/<task_id>/complete', methods=['POST'])
def complete_task(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if task.status != 'accepted':
        return jsonify({'error': '任务不在进行中'}), 400

    if task.runner_id != user.id:
        return jsonify({'error': '只有接单的人才能完成任务'}), 403

    task.status = 'completed'
    task.completed_at = datetime.utcnow()

    latest_location = LocationTrack.query.filter_by(task_id=task_id).order_by(LocationTrack.created_at.desc()).first()
    if latest_location:
        final_location = LocationTrack(
            task_id=task.id,
            runner_id=user.id,
            start_lat=latest_location.start_lat,
            start_lng=latest_location.start_lng,
            current_lat=latest_location.end_lat,
            current_lng=latest_location.end_lng,
            end_lat=latest_location.end_lat,
            end_lng=latest_location.end_lng,
            progress_percent=100.0,
            estimated_minutes_remaining=0
        )
        db.session.add(final_location)

    db.session.commit()

    return jsonify({
        'message': '任务完成',
        'task': task.to_dict()
    }), 200


@app.route('/api/tasks/<task_id>/rate', methods=['POST'])
def rate_task(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if task.status != 'completed':
        return jsonify({'error': '只能评价已完成的任务'}), 400

    data = request.get_json() or {}
    score = data.get('score')
    comment = data.get('comment', '')

    if score is None or score < 1 or score > 5:
        return jsonify({'error': '评分必须在1-5星之间'}), 400

    is_publisher = (task.publisher_id == user.id)
    is_runner = (task.runner_id == user.id)

    if not is_publisher and not is_runner:
        return jsonify({'error': '您没有权限评价此任务'}), 403

    if is_publisher:
        if task.publisher_rated:
            return jsonify({'error': '您已经评价过此任务'}), 400
        to_user_id = task.runner_id
        task.publisher_rated = True
    else:
        if task.runner_rated:
            return jsonify({'error': '您已经评价过此任务'}), 400
        to_user_id = task.publisher_id
        task.runner_rated = True

    if not to_user_id:
        return jsonify({'error': '被评价用户不存在'}), 400

    to_user = User.query.get(to_user_id)
    if not to_user:
        return jsonify({'error': '被评价用户不存在'}), 404

    rating = Rating(
        task_id=task_id,
        from_user_id=user.id,
        to_user_id=to_user_id,
        score=int(score),
        comment=comment
    )

    to_user.update_rating(int(score))

    db.session.add(rating)
    db.session.commit()

    return jsonify({
        'message': '评价成功',
        'rating': rating.to_dict(),
        'user_rating': to_user.rating_score
    }), 201


@app.route('/api/tasks/<task_id>', methods=['DELETE'])
def delete_task(task_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': '未登录'}), 401

    task = Task.query.get(task_id)
    if not task:
        return jsonify({'error': '任务不存在'}), 404

    if task.publisher_id != user.id:
        return jsonify({'error': '只能删除自己发布的任务'}), 403

    if task.status != 'pending':
        return jsonify({'error': '只能删除未接单的任务'}), 400

    db.session.delete(task)
    db.session.commit()

    return jsonify({'message': '任务已删除'}), 200


@app.route('/api/users/<user_id>/tasks/published', methods=['GET'])
def get_user_published_tasks(user_id):
    tasks = Task.query.filter_by(publisher_id=user_id).order_by(Task.is_urgent.desc(), Task.created_at.desc()).all()
    return jsonify([task.to_dict() for task in tasks]), 200


@app.route('/api/users/<user_id>/tasks/accepted', methods=['GET'])
def get_user_accepted_tasks(user_id):
    tasks = Task.query.filter_by(runner_id=user_id).order_by(Task.is_urgent.desc(), Task.created_at.desc()).all()
    return jsonify([task.to_dict() for task in tasks]), 200


@app.route('/api/users/<user_id>/ratings', methods=['GET'])
def get_user_ratings(user_id):
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404

    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)

    pagination = Rating.query.filter_by(to_user_id=user_id).order_by(
        Rating.created_at.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'user_id': user_id,
        'user_name': user.username,
        'rating_score': user.rating_score,
        'rating_count': user.rating_count,
        'ratings': [r.to_dict() for r in pagination.items],
        'total': pagination.total,
        'page': page,
        'per_page': per_page
    }), 200


def init_db():
    with app.app_context():
        db.create_all()

        if not User.query.filter_by(username='demo_publisher').first():
            publisher = User(username='demo_publisher')
            publisher.set_password('123456')
            publisher.role = 'publisher'
            db.session.add(publisher)

        if not User.query.filter_by(username='demo_runner').first():
            runner = User(username='demo_runner')
            runner.set_password('123456')
            runner.role = 'runner'
            db.session.add(runner)

        if not User.query.filter_by(username='low_rated_runner').first():
            low_runner = User(username='low_rated_runner')
            low_runner.set_password('123456')
            low_runner.role = 'runner'
            low_runner.rating_score = 2.5
            low_runner.rating_count = 5
            low_runner.is_restricted = True
            db.session.add(low_runner)

        db.session.commit()
        print('数据库初始化完成，演示账号已创建:')
        print('发布者账号: demo_publisher / 123456')
        print('跑腿者账号: demo_runner / 123456')
        print('低评分受限账号: low_rated_runner / 123456 (评分2.5，无法抢单)')


if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
