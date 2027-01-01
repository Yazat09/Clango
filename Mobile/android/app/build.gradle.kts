plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val syncClangoAssets = tasks.register("syncClangoAssets") {
    doLast {
        copy {
            from("${rootProject.projectDir}/../shared/clango-mobile.html")
            into("${projectDir}/src/main/assets/www")
        }
        copy {
            from("${rootProject.projectDir}/../../Resources/indian_names")
            into("${projectDir}/src/main/assets/indian_names")
        }
        copy {
            from("${rootProject.projectDir}/../../assets/clango.png")
            into("${projectDir}/src/main/res/drawable")
            rename { "ic_clango_logo.png" }
        }
    }
}

tasks.named("preBuild").configure {
    dependsOn(syncClangoAssets)
}

android {
    namespace = "com.yajatbhavsar.clango"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.yajatbhavsar.clango"
        minSdk = 26
        targetSdk = 34
        versionCode = 21
        versionName = "2.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
        debug {
            applicationIdSuffix = ""
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.11.0")
}
