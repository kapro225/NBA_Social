# Integration Guide: NBA Player Features

This guide explains how to integrate the NBA player features (player profiles, search, tagging) into your existing Flask app.

## Installation Steps

### 1. Install Required Dependencies

Add to your `requirements.txt`:

```
nba_api>=1.5.2  # NBA API client
```

Then install:
```bash
pip install -r requirements.txt
```

### 2. Update Database Schema

Run the migration SQL to add player-related tables:

```bash
mysql -u your_user -p your_database < migrations/001_add_player_tables.sql
```

Or run through Python:

```python
from flask import Flask
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
db = SQLAlchemy(app)

# After creating app and db, run migrations:
with app.app_context():
    db.create_all()
```

### 3. Add Models to app.py

Copy the models from `models_nba_players.py` into your `app.py` file. These should be added to your SQLAlchemy model definitions:

```python
# In app.py, near your other model definitions:

class Player(db.Model):
    __tablename__ = 'player'
    # ... (copy from models_nba_players.py)

class PlayerStats(db.Model):
    __tablename__ = 'player_stats_cache'
    # ... (copy from models_nba_players.py)

class PostPlayerTag(db.Model):
    __tablename__ = 'post_player_tag'
    # ... (copy from models_nba_players.py)
```

### 4. Add NBA API Client

Copy `nba_api_client.py` to your project root. Then import it in `app.py`:

```python
from nba_api_client import nba_client, get_all_players_cached, search_players_local
```

### 5. Add Player Routes

Add the routes from `routes_nba_players.py` to your `app.py`. Or better, create a blueprint:

```python
# In app.py, after creating Flask app:

from routes_nba_players import init_player_routes

app = Flask(__name__)
db = SQLAlchemy(app)
# ... other setup ...

# Initialize player routes
init_player_routes(app, db)

if __name__ == '__main__':
    app.run(debug=True)
```

### 6. Add JavaScript and CSS

Copy `static/js/player-autocomplete.js` to your project.

Include in your base template (before closing `</body>`):

```html
<script src="{{ url_for('static', filename='js/player-autocomplete.js') }}"></script>
```

### 7. Update Upload Template

Add player search component to your post creation template (`templates/upload.html`):

```html
<!-- In your upload.html form -->

<div class="form-group">
    {% include 'components_player_search.html' %}
</div>
```

### 8. Sync Players from NBA API

In your admin dashboard or a management script, sync players:

```python
from nba_api_client import get_all_players_cached

# In app context
with app.app_context():
    total, new = get_all_players_cached(db)
    print(f"Synced {total} total players, {len(new)} new")
```

Or create an admin endpoint:

```python
@app.route('/admin/sync-players', methods=['POST'])
@login_required
def sync_players():
    if not current_user or current_user.role != 'admin':
        return 'Unauthorized', 403
    
    from nba_api_client import get_all_players_cached
    total, new = get_all_players_cached(db)
    flash(f'Synced {total} players', 'success')
    return redirect(url_for('admin_dashboard'))
```

## File Structure After Integration

```
NBA_Social/
├── app.py                          (updated with models + routes)
├── nba_api_client.py               (new - NBA API integration)
├── requirements.txt                (updated with nba_api)
├── migrations/
│   └── 001_add_player_tables.sql   (new - database schema)
├── templates/
│   ├── player_profile.html         (new - player page)
│   ├── components_player_search.html (new - search UI)
│   └── upload.html                 (updated with player search)
├── static/
│   └── js/
│       └── player-autocomplete.js  (new - search/tagging JS)
└── static/
    └── style.css                   (add player styles)
```

## Usage Examples

### 1. Display Player Profile

Navigate to: `http://localhost:5000/player/2544` (LeBron James NBA ID)

### 2. Search Players API

```bash
curl http://localhost:5000/api/search/players?q=James&limit=10
```

Response:
```json
[
    {
        "id": 2544,
        "name": "LeBron James",
        "team": "LAL",
        "position": "F",
        "jersey": 23,
        "display": "LeBron James (LAL) - F"
    }
]
```

### 3. Tag Post with Player

```javascript
// From JavaScript
const form = new FormData();
form.append('player_id', 2544);

fetch('/post/123/tag-player', {
    method: 'POST',
    body: form
})
.then(r => r.json())
.then(data => console.log('Tagged:', data));
```

### 4. Get Player Stats

```bash
curl http://localhost:5000/api/players/2544/stats
```

## Key Features Breakdown

### 1. Player Search (/api/search/players)
- Real-time search as user types
- Returns top 20 matches by name similarity
- Used by autocomplete component

### 2. Player Profiles (/player/<id>)
- Displays player personal info (height, weight, college, draft info)
- Shows current season stats
- Lists all posts tagged with this player

### 3. Player Tagging
- Users can tag multiple players when creating posts
- Each post can have 0 or more players
- Creates many-to-many relationship via PostPlayerTag table

### 4. Stats Caching
- Player data cached in DB on first sync
- Stats cached per season to reduce NBA API calls
- Can be updated daily during NBA season

## Performance Considerations

### Caching Strategy
```python
# First time (slow, 2-3 seconds):
players = get_all_players_cached(db)  # Fetches from NBA API

# Subsequent calls (instant):
players = get_all_players_cached(db)  # Uses cache, expires in 6 hours
```

### Database Indexes
- `player(name)` - for search
- `player(team_id)` - for filtering
- `post_player_tag(post_id, player_id)` - for lookups

### API Rate Limits
- NBA API has no official rate limit
- Recommend: max 1 request/second to avoid blocks
- Backoff strategy implemented in `nba_api_client.py`

## Troubleshooting

### Error: "No module named 'nba_api'"
```bash
pip install nba_api
```

### Error: "Request failed with Cloudflare block"
- Ensure headers are set correctly in `nba_api_client.py`
- Check User-Agent and Referer are included
- Add backoff/retry logic (already implemented)

### Players not appearing in search
- Run sync: `/admin/sync-players`
- Check database: `SELECT COUNT(*) FROM player;`
- Verify imports in `app.py`

### Player profile page shows "No stats available"
- Stats cache is empty on first sync
- Stats will populate after first NBA API fetch
- Can also manually populate in admin panel

## Advanced Customization

### 1. Custom Player Search Ranking

Modify `search_players_local()` in `nba_api_client.py` to sort by:
- Teams the user follows
- Recently active players
- Popular players by post count

### 2. Add Player Videos

Extend `player_profile.html` to fetch and display:
- Highlight videos from YouTube
- Recent game footage
- Player interviews

### 3. Player Comparison

Create endpoint `/players/compare?p1=2544&p2=201935`:
- Side-by-side stats comparison
- Career stats progression charts
- Head-to-head matchup history

### 4. Real-time Stats Updates

Add scheduled job using Celery:
```python
from celery import Celery

@app.task
def update_player_stats():
    """Run daily during NBA season to update stats"""
    for player in Player.query.all():
        stats = nba_client.get_player_season_stats(player.id)
        # Update or create PlayerStats record
```

## Next Steps

1. **Test the integration** - Sync players and navigate to a player profile
2. **Customize styles** - Adjust colors and layout to match your app
3. **Add to existing posts** - Implement retrospective tagging for old posts
4. **Build leaderboards** - Most tagged players, most discussed, etc.
5. **Add player notifications** - Alert users about tagged players' big games

## Support & References

- NBA API Docs: https://github.com/swar/nba_api
- NBA Player IDs: https://stats.nba.com/
- SQLAlchemy Docs: https://docs.sqlalchemy.org/
- Flask Docs: https://flask.palletsprojects.com/
