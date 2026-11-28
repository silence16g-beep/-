plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.silence16g.tochkaentry"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.silence16g.tochkaentry"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "0.1.1-preview"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

}

tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
    compilerOptions.jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
}

dependencies {
    implementation(project(":analytics"))
}
