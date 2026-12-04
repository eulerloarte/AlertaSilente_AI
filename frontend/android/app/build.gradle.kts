plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.alertasilente.app"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.alertasilente.app"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
    }
    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    androidResources { noCompress += "tflite" }      // el modelo debe quedar sin comprimir en el APK
    sourceSets {
        // Las pruebas Kotlin viven en src/test/kotlin
        getByName("test").java.srcDirs("src/test/kotlin")
    }
}

dependencies {
    implementation("org.tensorflow:tensorflow-lite-task-audio:0.4.4")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.4")
    testImplementation("junit:junit:4.13.2")
}
