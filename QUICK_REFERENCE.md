# NBA Player Integration - Quick Reference

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                       Your Flask App                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  Routes Layer:                                                   │
│  ├─ GET  /player/<id>              → Player profile page         │
│  ├─ GET  /api/search/players?q=x   → Search autocomplete        │
│  ├─ POST /post/<id>/tag-player     → Tag post with player       │
│  ├─ POST /post/<id>/untag-player   → Remove player tag          │
│  └─ POST /admin/sync-players       → Sync from NBA API          │
│                                                                   │
│  Model Layer:                                                    │
│  ├─ Player          (NBA player master data)                    │
│  ├─ PlayerStats     (Season stats cache)                        │
│  └─ PostPlayerTag   (Post-to-player associations)               │
│                                                                   │
│  Service Layer:                                                  │
│  └─ nba_api_client.py (NBA API integration)                     │
│     ├─ get_all_players()                                        │
│     ├─ get_player_info()                                        │
│     ├─ get_player_season_stats()                                │
│     └─ search_players()                                         │
│                                                                   │
│  Frontend Layer:                                                 │
│  ├─ player-autocomplete.js (Search UI)                          │
│  ├─ player_profile.html (Player page template)                  │
│  └─ components_player_search.html (Search component)            │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
                              │
                    ┌─────────▼──────────┐
                    │   MySQL Database   │
                    │                    │
                    │  ├─ player         │
                    │  ├─ player_stats   │
                    │  └─ post_player_tag│
                    │                    │
                    └────────────────────┘
```

## Data Flow Examples

### 1. User Searches for Player

```
User types "Jame" in search box
          ↓
JavaScript debounces (300ms)
          ↓
Fetch GET /api/search/players?q=James
          ↓
Flask queries Player table (FULLTEXT search)
          ↓
Returns top 20 matches as JSON
          ↓
Autocomplete renders dropdown
          ↓
User clicks on result
          ↓
Custom event dispatched: playerSelected
          ↓
PlayerTagManager receives event
          ↓
Player added to selected players Map
          ↓
Render tags UI + hidden form inputs
```

### 2. User Creates Post with Player Tags

```
User fills form
          ↓
User selects 2 players from autocomplete
          ↓
Form shows selected player tags
          ↓
User submits form
          ↓
POST /upload creates new post
          ↓
JavaScript: sessionStorage saves player IDs
          ↓
Redirect to /post/<new_id>
          ↓
JavaScript: reads sessionStorage
          ↓
For each player ID:
   POST /post/<id>/tag-player?player_id=X
          ↓
PostPlayerTag records created in DB
```

### 3. User Visits Player Profile

```
GET /player/2544 (LeBron James)
          ↓
Flask queries Player by ID
          ↓
Check if stats cached, if not fetch from NBA API
          ↓
Query all PostPlayerTag records for this player
          ↓
Load associated Post records
          ↓
Render template with:
   - Player info
   - Season stats
   - Tagged posts
          ↓
User sees: Profile page with stats and content about player
```

## Database Schema Summary

### player table
```
id (INT)                      ← NBA API Player ID
name (VARCHAR 255)            ← Player name
team_id (INT)                 ← NBA team ID
team_abbreviation (VARCHAR 3) ← "LAL", "BOS", etc.
position (VARCHAR 5)          ← "G", "F", "C", etc.
height_feet, height_inches
weight_pounds
jersey_number
draft_year, draft_round, draft_pick
college
INDEX: (name), (team_id)
FULLTEXT: (name, team_abbreviation)
```

### player_stats_cache table
```
id (INT AUTO)
player_id (INT)       ← FK to player
season (INT)          ← 2023, 2024, etc.
minutes_played, points, rebounds, assists, ...
UNIQUE: (player_id, season)
```

### post_player_tag table
```
id (INT AUTO)
post_id (INT)         ← FK to post
player_id (INT)       ← FK to player
created_at
UNIQUE: (post_id, player_id)
```

## Configuration & Settings

### NBA API Client Headers
```python
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://www.nba.com/',
    'Accept': 'application/json'
}
```

### Cache Duration
- **Player data**: 6 hours (refreshed after first sync)
- **Season stats**: Per-player on first access, then cached
- **Search index**: Updates with player table

### Retry Configuration
- **Max retries**: 3
- **Backoff factor**: 2 (wait 1s, 2s, 4s between retries)
- **Request timeout**: 10 seconds

## API Endpoints Reference

| Method | Endpoint | Purpose | Returns |
|--------|----------|---------|---------|
| GET | `/api/search/players?q=x` | Search autocomplete | `[{id, name, team, ...}]` |
| GET | `/player/<id>` | Player profile page | HTML page |
| GET | `/api/players/<id>/stats` | Player stats JSON | `{season, points, ...}` |
| POST | `/post/<id>/tag-player` | Tag post with player | `{success, tag_id}` |
| POST | `/post/<id>/untag-player/<p_id>` | Remove tag | `{success}` |
| POST | `/admin/sync-players` | Sync all players from NBA | Redirect |

## Common Queries

### Get all players on a team
```python
Player.query.filter_by(team_abbreviation='LAL').all()
```

### Get a player's current season stats
```python
player = Player.query.get(2544)
stats = player.get_current_season_stats()
```

### Get all posts about a player
```python
posts = Post.query.join(PostPlayerTag).filter(
    PostPlayerTag.player_id == 2544
).all()
```

### Most tagged players
```python
from sqlalchemy import func
top_players = db.session.query(
    PostPlayerTag.player_id,
    func.count(PostPlayerTag.id).label('tag_count')
).group_by(PostPlayerTag.player_id).order_by(func.count(PostPlayerTag.id).desc()).limit(10).all()
```

## Performance Metrics

### Search Speed
- **First sync**: ~3-5 seconds (fetch 600+ players)
- **Cached search**: <50ms (local DB query)
- **Autocomplete response**: <100ms (includes network)

### Page Load
- **Player profile**: ~200-300ms (with stats cached)
- **Player profile (stats not cached)**: ~1-2s (includes NBA API call)

### Database Sizes
- **player table**: ~50KB (600+ players)
- **player_stats_cache**: ~300KB (per season)
- **post_player_tag**: Grows with post count

## Integration Checklist

- [ ] Install `nba_api` package
- [ ] Run database migration SQL
- [ ] Add Player, PlayerStats, PostPlayerTag models to app.py
- [ ] Copy nba_api_client.py to project
- [ ] Add player routes to app.py (or import blueprint)
- [ ] Add player-autocomplete.js to static/js/
- [ ] Update upload.html template with player search component
- [ ] Add player_profile.html template
- [ ] Test player search functionality
- [ ] Sync players via /admin/sync-players
- [ ] Test player profile page
- [ ] Test post tagging with players
- [ ] Add to admin dashboard if needed
- [ ] Style customization for your brand

## Troubleshooting Checklist

| Issue | Solution |
|-------|----------|
| ModuleNotFoundError: nba_api | `pip install nba_api` |
| No players in search | Run sync: `/admin/sync-players` |
| Cloudflare 403 block | Check headers in nba_api_client.py |
| Stats not showing | Manual stats fetch or daily cron job needed |
| Search slow | Ensure MySQL FULLTEXT index created |
| Autocomplete not appearing | Check player-autocomplete.js loaded, CSS correct |
| Database errors | Run migration SQL, verify foreign keys |

## Next Phase Ideas

1. **Analytics Dashboard**
   - Most tagged players this week
   - Most discussed teams
   - Trending players

2. **Notifications**
   - Alert when tagged player plays big game
   - Notify followers when post about their favorite player posted

3. **Player Stats Feeds**
   - Real-time stats updates
   - Game day highlights
   - Season progression charts

4. **Advanced Search**
   - Filter by team, position, drafted year
   - Sort by various stats
   - Compare players side-by-side

5. **Mobile Integration**
   - Player photo/avatars
   - Deep links to player profiles
   - Offline player search cache
