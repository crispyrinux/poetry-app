CREATE DATABASE IF NOT EXISTS identity_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS profile_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS poetry_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS analysis_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS theme_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS feed_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS search_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS like_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'identity_user'@'%' IDENTIFIED BY 'identity_local_password';
CREATE USER IF NOT EXISTS 'profile_user'@'%' IDENTIFIED BY 'profile_local_password';
CREATE USER IF NOT EXISTS 'poetry_user'@'%' IDENTIFIED BY 'poetry_local_password';
CREATE USER IF NOT EXISTS 'analysis_user'@'%' IDENTIFIED BY 'analysis_local_password';
CREATE USER IF NOT EXISTS 'theme_user'@'%' IDENTIFIED BY 'theme_local_password';
CREATE USER IF NOT EXISTS 'feed_user'@'%' IDENTIFIED BY 'feed_local_password';
CREATE USER IF NOT EXISTS 'search_user'@'%' IDENTIFIED BY 'search_local_password';
CREATE USER IF NOT EXISTS 'like_user'@'%' IDENTIFIED BY 'like_local_password';

GRANT ALL PRIVILEGES ON identity_db.* TO 'identity_user'@'%';
GRANT ALL PRIVILEGES ON profile_db.* TO 'profile_user'@'%';
GRANT ALL PRIVILEGES ON poetry_db.* TO 'poetry_user'@'%';
GRANT ALL PRIVILEGES ON analysis_db.* TO 'analysis_user'@'%';
GRANT ALL PRIVILEGES ON theme_db.* TO 'theme_user'@'%';
GRANT ALL PRIVILEGES ON feed_db.* TO 'feed_user'@'%';
GRANT ALL PRIVILEGES ON search_db.* TO 'search_user'@'%';
GRANT ALL PRIVILEGES ON like_db.* TO 'like_user'@'%';
